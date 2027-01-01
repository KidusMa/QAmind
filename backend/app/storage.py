"""Original files, in any S3-compatible store."""

import io
from functools import lru_cache

from minio import Minio
from minio.error import S3Error

from app.config import get_settings


class NotFound(Exception):
    pass


@lru_cache
def _client() -> Minio:
    s = get_settings()
    client = Minio(s.s3_endpoint, access_key=s.s3_access_key, secret_key=s.s3_secret_key, secure=s.s3_secure)
    if not client.bucket_exists(s.s3_bucket):
        try:
            client.make_bucket(s.s3_bucket)
        except S3Error as exc:
            if exc.code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                raise
    return client


def put(key: str, data: bytes) -> None:
    _client().put_object(get_settings().s3_bucket, key, io.BytesIO(data), len(data))


def get(key: str) -> bytes:
    try:
        response = _client().get_object(get_settings().s3_bucket, key)
    except S3Error as exc:
        if exc.code == "NoSuchKey":
            raise NotFound(key) from exc
        raise
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def delete_folder(prefix: str) -> None:
    bucket = get_settings().s3_bucket
    for found in _client().list_objects(bucket, prefix=prefix, recursive=True):
        _client().remove_object(bucket, found.object_name)


def delete(key: str) -> None:
    _client().remove_object(get_settings().s3_bucket, key)
