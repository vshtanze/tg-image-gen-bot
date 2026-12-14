# User-facing Telegram texts are in Russian on purpose (the bot audience is Russian-speaking).
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest

log = logging.getLogger(__name__)


def progress_bar(fraction: float, width: int = 10) -> str:
    fraction = max(0.0, min(1.0, fraction))
    filled = round(fraction * width)
    return "▓" * filled + "░" * (width - filled) + f" {round(fraction * 100)}%"


async def edit_or_send(bot: Bot, chat_id: int, message_id: int | None, text: str) -> None:
    """Обновляет статусное сообщение; если не вышло — шлёт новое."""
    if message_id:
        try:
            await bot.edit_message_text(text=text, chat_id=chat_id, message_id=message_id)
            return
        except TelegramBadRequest as e:
            if "message is not modified" in str(e):
                return
            log.debug("edit failed, sending new message: %s", e)
    await bot.send_message(chat_id, text)


TEXT_START = (
    "Привет! Я рисую картинки по описанию.\n\n"
    "Просто пришли текст, например:\n"
    "«рыжий кот-астронавт на Луне, кинематографичный свет»\n\n"
    "Лучше всего описывать по-английски или подробно: объект, стиль, свет, ракурс."
)

TEXT_REJECTED = "Такой запрос я выполнить не могу. Попробуй описать картинку иначе."
TEXT_TOO_LONG = "Слишком длинное описание — уложись в {limit} символов."
TEXT_OFFLINE = "Генератор сейчас выключен. Попробуй позже."
TEXT_PAUSED = "Генератор сейчас занят (на паузе). Попробуй чуть позже."
TEXT_BUSY = "Дождись, пока закончится предыдущая картинка 🙂"
TEXT_ENQUEUING = "⏳ Ставлю в очередь…"
TEXT_QUEUED = "⏳ В очереди: {pos}"
TEXT_ENQUEUE_FAILED = "Не получилось поставить задачу в очередь, попробуй ещё раз."
TEXT_PROCESSING = "🎨 Рисую…\n{bar}"
TEXT_RETRYING = "⚠️ Сбой при генерации, пробую ещё раз…"
TEXT_DONE = "✅ Готово за {sec:.0f} с"
TEXT_BLOCKED = "🚫 Картинка не прошла фильтр контента. Попробуй другое описание."
TEXT_FAILED = "😔 Не получилось сгенерировать. Попробуй ещё раз чуть позже."
TEXT_DELIVERY_FAILED = "Картинка готова, но отправить её не удалось. Попробуй ещё раз."
