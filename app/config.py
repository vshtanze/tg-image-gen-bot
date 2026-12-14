import os
from dataclasses import dataclass


def _req(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Environment variable {name} is not set")
    return value


def _opt_int(name: str) -> int | None:
    value = os.environ.get(name, "").strip()
    return int(value) if value else None


def _opt_float(name: str) -> float | None:
    value = os.environ.get(name, "").strip()
    return float(value) if value else None


@dataclass(frozen=True)
class Config:
    bot_token: str
    database_url: str
    amqp_url: str
    s3_endpoint: str
    s3_public_endpoint: str
    s3_access_key: str
    s3_secret_key: str
    s3_bucket: str
    admin_ids: frozenset[int]
    worker_offline_after_sec: int
    max_active_per_user: int
    max_prompt_len: int
    upload_url_ttl_sec: int
    gen_width: int | None
    gen_height: int | None
    gen_steps: int | None
    gen_cfg: float | None
    gen_negative: str


def load() -> Config:
    admin_ids = frozenset(
        int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x
    )
    return Config(
        bot_token=_req("BOT_TOKEN"),
        database_url=_req("DATABASE_URL"),
        amqp_url=_req("AMQP_URL"),
        s3_endpoint=_req("S3_ENDPOINT"),
        s3_public_endpoint=_req("S3_PUBLIC_ENDPOINT"),
        s3_access_key=_req("S3_ACCESS_KEY"),
        s3_secret_key=_req("S3_SECRET_KEY"),
        s3_bucket=os.environ.get("S3_BUCKET", "gen"),
        admin_ids=admin_ids,
        worker_offline_after_sec=int(os.environ.get("WORKER_OFFLINE_AFTER_SEC", "45")),
        max_active_per_user=int(os.environ.get("MAX_ACTIVE_PER_USER", "1")),
        max_prompt_len=int(os.environ.get("MAX_PROMPT_LEN", "1000")),
        upload_url_ttl_sec=int(os.environ.get("UPLOAD_URL_TTL_SEC", str(24 * 3600))),
        gen_width=_opt_int("GEN_WIDTH"),
        gen_height=_opt_int("GEN_HEIGHT"),
        gen_steps=_opt_int("GEN_STEPS"),
        gen_cfg=_opt_float("GEN_CFG"),
        gen_negative=os.environ.get("GEN_NEGATIVE", "").strip(),
    )
