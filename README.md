# bot — Telegram-бот генерации картинок

Python 3.12, aiogram 3, aio-pika, asyncpg, boto3. Запускается в Docker из репозитория `infra`
(`docker compose up -d --build bot`), все настройки — в `infra/.env`.

## Что делает

1. Принимает текст → проверяет стоп-листом (`data/stoplist.txt`).
2. Проверяет, что воркер онлайн и не на паузе (по heartbeat), и что у юзера нет активной задачи.
3. Пишет задачу в Postgres (`QUEUED`), кладёт в RabbitMQ `gen.tasks` вместе с presigned-ссылкой
   на загрузку картинки в S3.
4. Слушает `gen.status` → обновляет сообщение с прогресс-баром (не чаще раза в 3 с).
5. Слушает `gen.results` → `DONE`, забирает картинку из S3 и шлёт юзеру; или `FAILED`/`BLOCKED`.
6. Слушает `gen.tasks.dlq` → задачи, упавшие 3 раза, помечаются `FAILED`.
7. Слушает `gen.heartbeat` → таблица `worker_status`.

Бот — единственный писатель в Postgres. Воркер к базе доступа не имеет.

## Команды

- `/start`, `/help` — подсказка.
- `/stats` — для `ADMIN_IDS`: статус воркера и задачи за сутки.

## Структура

```
app/
  main.py        запуск: БД, S3, RabbitMQ, консьюмеры, polling
  handlers.py    команды и приём промпта
  consumers.py   обработка сообщений от воркера
  topology.py    схема очередей (одинаковая с worker!)
  db.py          запросы к Postgres
  storage.py     S3: presigned PUT, чтение картинок
  censor.py      нормализация и стоп-лист
  ui.py          тексты и прогресс-бар
data/stoplist.txt
```

## Локальный запуск без Docker

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export BOT_TOKEN=... DATABASE_URL=... AMQP_URL=... S3_ENDPOINT=... S3_PUBLIC_ENDPOINT=... S3_ACCESS_KEY=... S3_SECRET_KEY=...
python -m app.main
```
