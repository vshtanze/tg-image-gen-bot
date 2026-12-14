import logging
import uuid
from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from . import ui
from .context import App

log = logging.getLogger(__name__)
router = Router()


@router.message(CommandStart())
@router.message(Command("help"))
async def on_start(message: Message, app: App) -> None:
    user = message.from_user
    await app.db.upsert_user(user.id, user.username, user.first_name)
    await message.answer(ui.TEXT_START)


@router.message(Command("stats"))
async def on_stats(message: Message, app: App) -> None:
    if message.from_user.id not in app.cfg.admin_ids:
        return
    ready, alive = await app.db.worker_state(app.cfg.worker_offline_after_sec)
    worker = "готов" if ready else ("на паузе / ComfyUI недоступен" if alive else "офлайн")
    lines = [f"Воркер: {worker}", "", "За 24 часа:"]
    for row in await app.db.stats():
        avg = f", ср. {row['avg_time']} с" if row["avg_time"] is not None else ""
        lines.append(f"  {row['state']}: {row['cnt']}{avg}")
    await message.answer("\n".join(lines))


@router.message(F.text & ~F.text.startswith("/"))
async def on_prompt(message: Message, app: App) -> None:
    cfg = app.cfg
    user = message.from_user
    if await app.db.upsert_user(user.id, user.username, user.first_name):
        return  # забанен — молча игнорируем

    prompt = message.text.strip()
    if not prompt:
        return
    if len(prompt) > cfg.max_prompt_len:
        await message.answer(ui.TEXT_TOO_LONG.format(limit=cfg.max_prompt_len))
        return

    if app.censor.is_blocked(prompt):
        await app.db.log_rejection(user.id, prompt, "stoplist")
        await message.answer(ui.TEXT_REJECTED)
        return

    ready, alive = await app.db.worker_state(cfg.worker_offline_after_sec)
    if not ready:
        await message.answer(ui.TEXT_PAUSED if alive else ui.TEXT_OFFLINE)
        return

    if await app.db.active_tasks(user.id) >= cfg.max_active_per_user:
        await message.answer(ui.TEXT_BUSY)
        return

    task_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    object_key = f"results/{now:%Y/%m/%d}/{task_id}.png"
    params = {
        "width": cfg.gen_width,
        "height": cfg.gen_height,
        "steps": cfg.gen_steps,
        "cfg": cfg.gen_cfg,
        "seed": None,
    }
    negative = cfg.gen_negative

    await app.db.create_task(task_id, user.id, message.chat.id, prompt, negative, params, object_key)
    status = await message.answer("⏳ Ставлю в очередь…", reply_to_message_id=message.message_id)
    await app.db.set_status_message(task_id, status.message_id)

    payload = {
        "task_id": str(task_id),
        "user_id": user.id,
        "chat_id": message.chat.id,
        "prompt": prompt,
        "negative_prompt": negative,
        "params": params,
        "object_key": object_key,
        "upload_url": app.storage.presign_put(object_key, cfg.upload_url_ttl_sec),
        "created_at": now.isoformat(),
    }
    try:
        await app.mq.publish_task(payload)
    except Exception:
        log.exception("publish failed for task %s", task_id)
        await app.db.mark_failed(task_id, "FAILED", "ENQUEUE_FAILED", None)
        await ui.edit_or_send(message.bot, message.chat.id, status.message_id, ui.TEXT_ENQUEUE_FAILED)
        return

    position = await app.db.queue_position(task_id)
    await ui.edit_or_send(
        message.bot, message.chat.id, status.message_id, ui.TEXT_QUEUED.format(pos=max(position, 1))
    )
    log.info("task %s queued by user %s", task_id, user.id)
