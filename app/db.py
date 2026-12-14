import json
import uuid

import asyncpg

FINAL_STATES = ("DONE", "FAILED", "BLOCKED")


class Db:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    @classmethod
    async def connect(cls, dsn: str) -> "Db":
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5)
        return cls(pool)

    async def close(self) -> None:
        await self.pool.close()

    # --- users ---------------------------------------------------------------

    async def upsert_user(self, user_id: int, username: str | None, first_name: str | None) -> bool:
        """Создаёт/обновляет пользователя. Возвращает True, если он забанен."""
        row = await self.pool.fetchrow(
            """
            INSERT INTO users (id, username, first_name) VALUES ($1, $2, $3)
            ON CONFLICT (id) DO UPDATE
              SET username = EXCLUDED.username,
                  first_name = EXCLUDED.first_name,
                  last_seen_at = now()
            RETURNING is_banned
            """,
            user_id, username, first_name,
        )
        return bool(row["is_banned"])

    async def log_rejection(self, user_id: int, prompt: str, reason: str) -> None:
        await self.pool.execute(
            "INSERT INTO prompt_rejections (user_id, prompt, reason) VALUES ($1, $2, $3)",
            user_id, prompt, reason,
        )

    # --- tasks ---------------------------------------------------------------

    async def active_tasks(self, user_id: int) -> int:
        return await self.pool.fetchval(
            "SELECT count(*) FROM tasks WHERE user_id = $1 AND state IN ('QUEUED', 'PROCESSING')",
            user_id,
        )

    async def create_task(
        self,
        task_id: uuid.UUID,
        user_id: int,
        chat_id: int,
        prompt: str,
        negative_prompt: str,
        params: dict,
        object_key: str,
    ) -> None:
        await self.pool.execute(
            """
            INSERT INTO tasks (id, user_id, chat_id, prompt, negative_prompt, params, state, object_key)
            VALUES ($1, $2, $3, $4, $5, $6::jsonb, 'QUEUED', $7)
            """,
            task_id, user_id, chat_id, prompt, negative_prompt, json.dumps(params), object_key,
        )

    async def set_status_message(self, task_id: uuid.UUID, message_id: int) -> None:
        await self.pool.execute(
            "UPDATE tasks SET status_message_id = $2, updated_at = now() WHERE id = $1",
            task_id, message_id,
        )

    async def get_task(self, task_id: uuid.UUID) -> asyncpg.Record | None:
        return await self.pool.fetchrow("SELECT * FROM tasks WHERE id = $1", task_id)

    async def queue_position(self, task_id: uuid.UUID) -> int:
        return await self.pool.fetchval(
            """
            SELECT count(*) FROM tasks
            WHERE state = 'QUEUED'
              AND created_at <= (SELECT created_at FROM tasks WHERE id = $1)
            """,
            task_id,
        )

    async def mark_processing(self, task_id: uuid.UUID, attempt: int) -> bool:
        row = await self.pool.fetchrow(
            """
            UPDATE tasks
               SET state = 'PROCESSING',
                   attempt = GREATEST(attempt, $2),
                   started_at = COALESCE(started_at, now()),
                   updated_at = now()
             WHERE id = $1 AND state IN ('QUEUED', 'PROCESSING')
            RETURNING id
            """,
            task_id, attempt,
        )
        return row is not None

    async def mark_done(
        self,
        task_id: uuid.UUID,
        object_key: str,
        gen_time_sec: float | None,
        nsfw_score: float | None,
        width: int | None,
        height: int | None,
        extra_params: dict,
    ) -> bool:
        """Переводит задачу в DONE. False — если задача уже была в финальном состоянии (дубль)."""
        row = await self.pool.fetchrow(
            """
            UPDATE tasks
               SET state = 'DONE',
                   object_key = $2,
                   gen_time_sec = $3,
                   nsfw_score = $4,
                   width = $5,
                   height = $6,
                   params = params || $7::jsonb,
                   finished_at = now(),
                   updated_at = now()
             WHERE id = $1 AND state NOT IN ('DONE', 'FAILED', 'BLOCKED')
            RETURNING id
            """,
            task_id, object_key, gen_time_sec, nsfw_score, width, height, json.dumps(extra_params),
        )
        return row is not None

    async def mark_failed(
        self,
        task_id: uuid.UUID,
        state: str,
        error_code: str,
        error_message: str | None,
        nsfw_score: float | None = None,
    ) -> bool:
        row = await self.pool.fetchrow(
            """
            UPDATE tasks
               SET state = $2,
                   error_code = $3,
                   error_message = $4,
                   nsfw_score = COALESCE($5, nsfw_score),
                   finished_at = now(),
                   updated_at = now()
             WHERE id = $1 AND state NOT IN ('DONE', 'FAILED', 'BLOCKED')
            RETURNING id
            """,
            task_id, state, error_code, error_message, nsfw_score,
        )
        return row is not None

    # --- workers -------------------------------------------------------------

    async def upsert_worker(
        self,
        worker_id: str,
        paused: bool,
        comfy_ok: bool,
        current_task: uuid.UUID | None,
        info: dict,
    ) -> None:
        await self.pool.execute(
            """
            INSERT INTO worker_status (worker_id, last_seen, paused, comfy_ok, current_task, info)
            VALUES ($1, now(), $2, $3, $4, $5::jsonb)
            ON CONFLICT (worker_id) DO UPDATE
              SET last_seen = now(),
                  paused = EXCLUDED.paused,
                  comfy_ok = EXCLUDED.comfy_ok,
                  current_task = EXCLUDED.current_task,
                  info = EXCLUDED.info
            """,
            worker_id, paused, comfy_ok, current_task, json.dumps(info),
        )

    async def worker_state(self, offline_after_sec: int) -> tuple[bool, bool]:
        """(есть ли готовый воркер, есть ли вообще живой воркер)."""
        row = await self.pool.fetchrow(
            """
            SELECT coalesce(bool_or(NOT paused AND comfy_ok), false) AS ready,
                   count(*) > 0 AS alive
              FROM worker_status
             WHERE last_seen > now() - make_interval(secs => $1)
            """,
            offline_after_sec,
        )
        return bool(row["ready"]), bool(row["alive"])

    async def stats(self) -> list[asyncpg.Record]:
        return await self.pool.fetch(
            """
            SELECT state, count(*) AS cnt, round(avg(gen_time_sec)::numeric, 1) AS avg_time
              FROM tasks
             WHERE created_at > now() - interval '24 hours'
             GROUP BY state ORDER BY state
            """
        )
