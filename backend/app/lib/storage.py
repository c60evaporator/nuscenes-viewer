import functools
from pathlib import Path

import boto3
import botocore.exceptions
from botocore.config import Config

from app.core.config import settings
from app.lib.paths import data_key, resolve_data_path


def _is_local() -> bool:
    return settings.DEPLOY_ENV == "local"


@functools.lru_cache(maxsize=1)
def _s3_client():
    return boto3.client(
        "s3",
        region_name="ap-northeast-1",
        endpoint_url="https://s3.ap-northeast-1.amazonaws.com",  # To avoid unforeseen redirection that may cause CORS issues
        config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
    )


# データの位置は (dataroot, relative_path) の組で一意に決まり、3 経路すべてが
# この同じ組から導ける。dataroot は datasets.dataroot / map_sets.dataroot が持つ
# DATA_ROOT からの相対パス（例: 'nuscenes', 'maps1'）、relative_path は
# nuScenes の sd.filename と同じ形式（例: 'samples/CAM_FRONT/xxxx.jpg'、
# 'maps/36092f0b03a857c6a3403e25b4b7aab3.png'）。
#
#   ローカル:    DATA_ROOT / {dataroot} / {relative_path}
#   S3 キー:     data/{dataroot}/{relative_path}
#   CloudFront:  {CLOUDFRONT_DATA_URL}/data/{dataroot}/{relative_path}
#
# 旧レイアウト（dataroot の無い data/{relative_path}）へのフォールバックは持たない。
# 持つと「どちらの構造なのか」が実行時まで分からず、障害調査が難しくなるため。
#
# 将来マルチテナント化して CloudFront の署名 URL / cookie を導入する場合も、
# このキー構造（data/{dataroot}/{relative}）は変えず、org 境界は上位に足す想定
# （data/{org_id}/{dataroot}/{relative}）。


def get_local_path(dataroot: str, relative_path: str) -> Path:
    """ローカル環境の実ファイルパス（DATA_ROOT 配下であることを検証済み）."""
    return resolve_data_path(dataroot, relative_path)


def get_s3_key(dataroot: str, relative_path: str) -> str:
    """S3 オブジェクトキー: data/{dataroot}/{relative_path}."""
    return f"data/{data_key(dataroot, relative_path)}"


def get_cloudfront_url(dataroot: str, relative_path: str) -> str:
    """AWS環境専用。CloudFront経由の固定URLを返し、キャッシュによる高速化を図る。公開データの配信に適している。"""
    return f"{settings.CLOUDFRONT_DATA_URL}/{get_s3_key(dataroot, relative_path)}"


def read_file(dataroot: str, relative_path: str) -> bytes:
    """
    local: DATA_ROOT / dataroot / relative_path から読み込む
    aws:   S3_DATA_BUCKET の data/{dataroot}/{relative_path} から読み込む
    """
    if _is_local():
        path = get_local_path(dataroot, relative_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")
        return path.read_bytes()
    key = get_s3_key(dataroot, relative_path)
    try:
        obj = _s3_client().get_object(Bucket=settings.S3_DATA_BUCKET, Key=key)
        return obj["Body"].read()
    except botocore.exceptions.ClientError as e:
        if e.response["Error"]["Code"] == "NoSuchKey":
            raise FileNotFoundError(f"S3 key not found: {key}")
        raise


def file_exists(dataroot: str, relative_path: str) -> bool:
    """ファイルの実在を確認する（local / aws のどちらでも動く）.

    インポート時の basemap 探索（lib/basemap.resolve_basemap_path）で使う。
    ローカルの Path.is_file() だけだと、データボリュームを持たない AWS の
    import タスクでは basemap_path が常に NULL になってしまうため、
    aws 環境では S3 の head_object で確認する。
    """
    if _is_local():
        return get_local_path(dataroot, relative_path).is_file()
    try:
        _s3_client().head_object(
            Bucket=settings.S3_DATA_BUCKET, Key=get_s3_key(dataroot, relative_path)
        )
        return True
    except botocore.exceptions.ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return False
        raise


def get_presigned_url(dataroot: str, relative_path: str, expires_in: int = 1800) -> str:
    """AWS 環境専用。S3 から直接ダウンロードできる署名付きURL生成する。認証付き＆同一端末でのアクセスに適している。"""
    return _s3_client().generate_presigned_url(
        "get_object",
        Params={
            "Bucket":               settings.S3_DATA_BUCKET,
            "Key":                  get_s3_key(dataroot, relative_path),
            "ResponseCacheControl": "public, max-age=86400",
        },
        ExpiresIn=expires_in,
    )
