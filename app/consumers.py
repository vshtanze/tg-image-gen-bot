"""Handles messages from the worker: status, results, heartbeat and dead-lettered tasks (DLQ).
The bot is the only writer to Postgres."""
import json
import logging
import time
import uuid

from aiogram import Bot
from aiogram.types import BufferedInputFile
from aio_pika.abc import AbstractIncomingMessage

from . import ui
from .context import App

log = logging.getLogger(__name__)

PROGRESS_EDIT_INTERVAL_SEC = 3.0
CAPTION_LIMIT = 900


class Consumers:
    def __init__(self, app: App, bot: Bot):
        self.app = app
        self.bot = bot
        self._last_edit: dict[uuid.UUID, float] = {}

    # --- results ----------------------------------------------------------

    async def on_result(self, message: AbstractIncomingMessage) -> None:
        async with message.process(requeue=False, ignore_processed=True):
            data = json.loads(message.body)
            task_id = uuid.UUID(data["task_id"])
            db = self.app.db

            if data.get("state") == "done":
                updated = await db.mark_done(
                    task_id,
                    object_key=data["object_key"],
                    gen_time_sec=data.get("gen_time_sec"),
                    nsfw_score=data.get("nsfw_score"),
                    width=data.get("width"),
                    height=data.get("height"),
                    extra_params={"seed": data.get("seed"), "worker_id": data.get("worker_id")},
                )
                if not updated:
                    log.info("duplicate result for %s ignored", task_id)
                    return
                task = await db.get_task(task_id)
                await self._deliver(task, data)
            else:
                code = data.get("error_code") or "UNKNOWN"
                state = "BLOCKED" if code == "NSFW_OUTPUT_BLOCKED" else "FAILED"
                updated = await db.mark_failed(
                    task_id, state, code, data.get("error_message"), data.get("nsfw_score")
                )
                if not updated:
                    return
                task = await db.get_task(task_id)
                text = ui.TEXT_BLOCKED if state == "BLOCKED" else ui.TEXT_FAILED
                await ui.edit_or_send(self.bot, task["chat_id"], task["status_message_id"], text)

            self._last_edit.pop(task_id, None)

    async def _deliver(self, task, data: dict) -> None:
        chat_id = task["chat_id"]
        try:
            image = await self.app.storage.get_bytes(task["object_key"])
            caption = task["prompt"]
            if len(caption) > CAPTION_LIMIT:
                caption = caption[: CAPTION_LIMIT - 1] + "…"
            await self.bot.send_photo(
                chat_id,
                BufferedInputFile(image, filename=f"{task['id']}.png"),
                caption=caption,
            )
            await ui.edit_or_send(
                self.bot, chat_id, task["status_message_id"],
                ui.TEXT_DONE.format(sec=data.get("gen_time_sec") or 0),
            )
        except Exception:
            log.exception("delivery failed for task %s", task["id"])
            await ui.edit_or_send(self.bot, chat_id, task["status_message_id"], ui.TEXT_DELIVERY_FAILED)

    # --- status / progress --------------------------------------------------

    async def on_status(self, message: AbstractIncomingMessage) -> None:
        async with message.process(requeue=False, ignore_processed=True):
            data = json.loads(message.body)
            task_id = uuid.UUID(data["task_id"])
            state = data.get("state")
            db = self.app.db

            if state == "processing":
                if not await db.mark_processing(task_id, int(data.get("attempt") or 1)):
                    return  # task already finished
                now = time.monotonic()
                progress = float(data.get("progress") or 0)
                last = self._last_edit.get(task_id)
                if last is not None and now - last < PROGRESS_EDIT_INTERVAL_SEC and progress < 1:
                    return
                self._last_edit[task_id] = now
                task = await db.get_task(task_id)
                text = ui.TEXT_PROCESSING.format(bar=ui.progress_bar(progress))
                await ui.edit_or_send(self.bot, task["chat_id"], task["status_message_id"], text)

            elif state == "retrying":
                task = await db.get_task(task_id)
                if task and task["state"] not in ("DONE", "FAILED", "BLOCKED"):
                    self._last_edit.pop(task_id, None)
                    await ui.edit_or_send(
                        self.bot, task["chat_id"], task["status_message_id"], ui.TEXT_RETRYING
                    )

    # --- heartbeat -----------------------------------------------------------

    async def on_heartbeat(self, message: AbstractIncomingMessage) -> None:
        async with message.process(requeue=False, ignore_processed=True):
            data = json.loads(message.body)
            current = data.get("current_task")
            await self.app.db.upsert_worker(
                worker_id=data["worker_id"],
                paused=bool(data.get("paused")),
                comfy_ok=bool(data.get("comfy_ok")),
                current_task=uuid.UUID(current) if current else None,
                info={k: v for k, v in data.items() if k not in ("worker_id", "current_task")},
            )

    # --- tasks that ran out of attempts -----------------------------------------

    async def on_dead_letter(self, message: AbstractIncomingMessage) -> None:
        async with message.process(requeue=False, ignore_processed=True):
            try:
                data = json.loads(message.body)
                task_id = uuid.UUID(data["task_id"])
            except Exception:
                log.error("unparseable message in DLQ: %r", message.body[:200])
                return
            log.warning("task %s dead-lettered", task_id)
            if await self.app.db.mark_failed(task_id, "FAILED", "RETRIES_EXHAUSTED", None):
                task = await self.app.db.get_task(task_id)
                await ui.edit_or_send(self.bot, task["chat_id"], task["status_message_id"], ui.TEXT_FAILED)
                self._last_edit.pop(task_id, None)
