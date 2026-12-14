import asyncio
import logging
from pathlib import Path

from aiogram import Bot, Dispatcher

from . import topology
from .censor import Censor
from .config import load
from .consumers import Consumers
from .context import App
from .db import Db
from .handlers import router
from .mq import Mq
from .storage import Storage

BASE_DIR = Path(__file__).resolve().parent.parent


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg = load()

    db = await Db.connect(cfg.database_url)
    storage = Storage(cfg)
    await storage.ensure_bucket()
    censor = Censor(BASE_DIR / "data" / "stoplist.txt")
    mq = await Mq.connect(cfg.amqp_url)

    app = App(cfg=cfg, db=db, storage=storage, censor=censor, mq=mq)
    bot = Bot(cfg.bot_token)
    dp = Dispatcher(app=app)
    dp.include_router(router)

    consumers = Consumers(app, bot)
    await mq.consume(topology.Q_RESULTS, consumers.on_result)
    await mq.consume(topology.Q_STATUS, consumers.on_status)
    await mq.consume(topology.Q_HEARTBEAT, consumers.on_heartbeat)
    await mq.consume(topology.Q_DLQ, consumers.on_dead_letter)

    logging.getLogger(__name__).info("bot started")
    try:
        await dp.start_polling(bot)
    finally:
        await mq.close()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
