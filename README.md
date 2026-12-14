# bot — Telegram image generation bot

Python 3.12, aiogram 3, aio-pika, asyncpg, boto3. Runs in Docker from the `infra` repo
(`docker compose up -d --build bot`); all settings live in `infra/.env`.

## What it does

1. Receives text and checks it against the stop list (`data/stoplist.txt`).
2. Checks that the worker is online and not paused (via heartbeat), and that the user has no active task.
3. Writes the task to Postgres (`QUEUED`) and publishes it to RabbitMQ `gen.tasks` together with a
   presigned URL for uploading the image to S3.
4. Consumes `gen.status` and updates the progress-bar message (at most once every 3 s).
5. Consumes `gen.results`: `DONE` -> fetches the image from S3 and sends it; or `FAILED`/`BLOCKED`.
6. Consumes `gen.tasks.dlq`: tasks that failed 3 times are marked `FAILED`.
7. Consumes `gen.heartbeat` -> table `worker_status`.

The bot is the only writer to Postgres. The worker has no database access.
User-facing Telegram texts (`app/ui.py`) are in Russian on purpose.

## Commands

- `/start`, `/help` — usage hint.
- `/stats` — for `ADMIN_IDS`: worker status and tasks for the last 24h.

## Layout

```
app/
  main.py        startup: DB, S3, RabbitMQ, consumers, polling
  handlers.py    commands and prompt intake
  consumers.py   messages from the worker
  topology.py    queue layout (must match the worker!)
  db.py          Postgres queries
  storage.py     S3: presigned PUT, reading images
  censor.py      normalization and stop list
  ui.py          texts and progress bar
data/stoplist.txt
```

## Running locally without Docker

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export BOT_TOKEN=... DATABASE_URL=... AMQP_URL=... S3_ENDPOINT=... S3_PUBLIC_ENDPOINT=... S3_ACCESS_KEY=... S3_SECRET_KEY=...
python -m app.main
```
