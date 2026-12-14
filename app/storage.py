import asyncio

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from .config import Config


class Storage:
    """S3 (SeaweedFS). The bot reads images via the internal address and gives the worker
    a presigned PUT URL on the VPN/LAN address, so the worker has no S3 keys."""

    def __init__(self, cfg: Config):
        common = dict(
            aws_access_key_id=cfg.s3_access_key,
            aws_secret_access_key=cfg.s3_secret_key,
            region_name="us-east-1",
            config=BotoConfig(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )
        self._internal = boto3.client("s3", endpoint_url=cfg.s3_endpoint, **common)
        self._public = boto3.client("s3", endpoint_url=cfg.s3_public_endpoint, **common)
        self.bucket = cfg.s3_bucket

    async def ensure_bucket(self) -> None:
        def _ensure():
            try:
                self._internal.head_bucket(Bucket=self.bucket)
            except ClientError:
                self._internal.create_bucket(Bucket=self.bucket)

        await asyncio.to_thread(_ensure)

    def presign_put(self, key: str, ttl_sec: int) -> str:
        return self._public.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=ttl_sec,
        )

    async def get_bytes(self, key: str) -> bytes:
        def _get():
            return self._internal.get_object(Bucket=self.bucket, Key=key)["Body"].read()

        return await asyncio.to_thread(_get)
