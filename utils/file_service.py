"""文件存储服务 — MinIO 操作封装。

提供临时上传、文件移动、删除、预签名 URL 生成等通用操作。
依赖 django-storages 配置的 MinIO/S3 后端。
"""

import uuid
from datetime import timedelta

import boto3
from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

_client = None


def _get_client():
    """获取 boto3 S3 client（单例复用）。"""
    global _client
    if _client is not None:
        return _client
    storage = settings.STORAGES["default"]
    opts = storage["OPTIONS"]
    _client = boto3.client(
        "s3",
        endpoint_url=opts["endpoint_url"],
        aws_access_key_id=opts["access_key"],
        aws_secret_access_key=opts["secret_key"],
    )
    return _client


def _bucket() -> str:
    return settings.STORAGES["default"]["OPTIONS"]["bucket_name"]


def _make_key(user_id: int, ext: str | None = None) -> str:
    """生成唯一文件名。"""
    name = uuid.uuid4().hex
    ext = ext.lstrip(".") if ext else ""
    return f"{name}.{ext}" if ext else name


def upload_temp(user_id: int, file: UploadedFile, file_type: str) -> dict:
    """上传文件到临时目录。

    Args:
        user_id: 上传用户 ID
        file: Django UploadedFile
        file_type: 文件类型标识（如 "avatar"、"document"）

    Returns:
        {"url": "预签名 URL", "path": "temp/1/abc.jpg"}
    """
    ext = file.name.rsplit(".", 1)[-1] if "." in file.name else ""
    key = f"temp/{user_id}/{_make_key(user_id, ext)}"

    client = _get_client()
    extra = {"ContentType": file.content_type or "application/octet-stream"}
    client.upload_fileobj(file, _bucket(), key, ExtraArgs=extra)

    url = generate_presigned_url(key)
    return {"url": url, "path": key}


def upload_temp_batch(user_id: int, files: list[UploadedFile], file_type: str) -> list[dict]:
    """批量上传文件到临时目录。"""
    return [upload_temp(user_id, f, file_type) for f in files]


def move(from_path: str, to_dir: str, user_id: int) -> str:
    """将文件从临时目录移动到永久目录（copy + delete）。

    Args:
        from_path: 源文件 key
        to_dir: 目标目录名（如 "avatars"）
        user_id: 用户 ID

    Returns:
        新的存储 key
    """
    ext = from_path.rsplit(".", 1)[-1] if "." in from_path else ""
    new_key = f"{to_dir}/{user_id}/{_make_key(user_id, ext)}"

    client = _get_client()
    bucket = _bucket()
    client.copy_object(
        Bucket=bucket,
        Key=new_key,
        CopySource={"Bucket": bucket, "Key": from_path},
    )
    client.delete_object(Bucket=bucket, Key=from_path)
    return new_key


def delete(path: str) -> None:
    """删除指定文件。"""
    _get_client().delete_object(Bucket=_bucket(), Key=path)


def generate_presigned_url(path: str, expires: int = 3600) -> str:
    """生成预签名 URL（默认 1 小时有效）。"""
    return _get_client().generate_presigned_url(
        "get_object",
        Params={"Bucket": _bucket(), "Key": path},
        ExpiresIn=expires,
    )


def clean_expired_temp(hours: int = 24) -> int:
    """清理超过指定小时数的临时文件。

    Args:
        hours: 超时小时数

    Returns:
        删除的文件数
    """
    client = _get_client()
    bucket = _bucket()
    deleted = 0

    objs = client.list_objects_v2(Bucket=bucket, Prefix="temp/")
    if "Contents" not in objs:
        return 0

    cutoff = timezone.now() - timedelta(hours=hours)
    for obj in objs["Contents"]:
        if obj["LastModified"].replace(tzinfo=None) < cutoff:
            client.delete_object(Bucket=bucket, Key=obj["Key"])
            deleted += 1
    return deleted
