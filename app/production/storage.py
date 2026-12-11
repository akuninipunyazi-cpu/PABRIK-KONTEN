from __future__ import annotations

from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config.settings import Settings


class ObjectStorage:
    def __init__(self, settings: Settings) -> None:
        access_key = settings.minio_access_key.get_secret_value() if settings.minio_access_key else ""
        secret_key = settings.minio_secret_key.get_secret_value() if settings.minio_secret_key else ""
        if not access_key or not secret_key:
            raise RuntimeError("MINIO_ACCESS_KEY and MINIO_SECRET_KEY are required")
        if not settings.minio_endpoint.startswith(("http://", "https://")):
            raise RuntimeError("MINIO_ENDPOINT must be an HTTP(S) URL")
        self.settings = settings
        self.bucket = settings.minio_bucket
        self.client = self._client(settings.minio_endpoint, access_key, secret_key)
        self.public_client = self._client(
            settings.minio_public_endpoint or settings.minio_endpoint, access_key, secret_key
        )
        self.ensure_bucket()

    def _client(self, endpoint: str, access_key: str, secret_key: str):
        return boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=self.settings.minio_region,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )

    def ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code not in {"404", "NoSuchBucket", "NotFound"}:
                raise
            try:
                self.client.create_bucket(Bucket=self.bucket)
            except ClientError as create_error:
                if str(create_error.response.get("Error", {}).get("Code", "")) not in {
                    "BucketAlreadyOwnedByYou", "BucketAlreadyExists"
                }:
                    raise
        try:
            self.client.put_bucket_cors(
                Bucket=self.bucket,
                CORSConfiguration={
                    "CORSRules": [
                        {
                            "AllowedMethods": ["GET", "HEAD"],
                            "AllowedOrigins": ["*"],
                            "AllowedHeaders": ["*"],
                            "ExposeHeaders": ["ETag", "Content-Length", "Content-Type"],
                            "MaxAgeSeconds": 3600,
                        }
                    ]
                },
            )
        except ClientError:
            # Some S3-compatible providers do not support bucket CORS configuration.
            pass

    def put_bytes(self, key: str, body: bytes, content_type: str) -> None:
        self.client.put_object(
            Bucket=self.bucket, Key=key, Body=body, ContentType=content_type
        )

    def put_file(self, key: str, path: str | Path, content_type: str) -> None:
        self.client.upload_file(
            str(path), self.bucket, key, ExtraArgs={"ContentType": content_type}
        )

    def get_file(self, key: str, path: str | Path) -> None:
        self.client.download_file(self.bucket, key, str(path))

    def signed_url(self, key: str, *, public: bool = True, expires: int | None = None) -> str:
        client = self.public_client if public else self.client
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires or self.settings.video_preview_ttl_seconds,
        )
