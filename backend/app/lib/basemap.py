"""basemap 画像（マップの下敷き PNG）のパス解決とパス検証.

basemap の配信元は `map_meta.basemap_path`（DB）であり、ここはその値を
**投入時に決める**ためのユーティリティと、**配信時に検証する**ためのガードを持つ。
"""
import logging
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)

# nuScenes 標準 4 ロケーションの semantic prior マスク PNG。
# map expansion の JSON にはこのファイル名が含まれず（本体データセットの map.json 側にある）、
# ロケーション名でもないハッシュ名で配布されるため、ここが唯一の対応表になる。
NUSCENES_SEMANTIC_PRIOR_BASEMAPS: dict[str, str] = {
    "boston-seaport":           "maps/36092f0b03a857c6a3403e25b4b7aab3.png",
    "singapore-hollandvillage": "maps/37819e65e09e5547b8a3ceaefba56bb2.png",
    "singapore-onenorth":       "maps/53992ee3023e5494b90c316c183be829.png",
    "singapore-queenstown":     "maps/93406b464a165eaba6d9de76ca09f5da.png",
}


def resolve_basemap_path(data_root: str, location: str) -> str | None:
    """location に対応する basemap 画像の相対パスを返す（見つからなければ None）.

    探索順:
      1. maps/{location}.png            … CARLA など独自マップの慣例
      2. 上記の nuScenes 対応表          … 標準 4 ロケーション
      3. maps/basemap/{location}.png    … map expansion 同梱のカラー basemap

    実在するファイルのみを返す（DB に配信できないパスを入れないため）。
    """
    candidates = [f"maps/{location}.png"]
    known = NUSCENES_SEMANTIC_PRIOR_BASEMAPS.get(location)
    if known:
        candidates.append(known)
    candidates.append(f"maps/basemap/{location}.png")

    root = Path(data_root)
    for rel in candidates:
        if (root / rel).is_file():
            return rel

    logger.warning(
        "[%s] basemap 画像が見つかりません（探索: %s）。basemap_path は NULL にします。",
        location, ", ".join(candidates),
    )
    return None


class UnsafeBasemapPath(ValueError):
    """DB 由来の basemap_path がデータルート外を指していた場合に送出する."""


def assert_within_dataroot(relative_path: str) -> str:
    """相対パスがデータルート配下に収まることを検証して返す.

    basemap_path は DB 由来（インポート時に書き込まれる）だが、配信時にも
    「絶対パス」「`..` による脱出」を弾いてデータルート外へ出られないようにする。
    aws 環境では S3 キーの前置き（data/）が壊れないことの検証を兼ねる。
    """
    if not relative_path or Path(relative_path).is_absolute() or "\\" in relative_path:
        raise UnsafeBasemapPath(f"Invalid basemap path: {relative_path!r}")

    root = Path(settings.NUSCENES_DATAROOT).resolve()
    # ファイルが未配置でも判定できるよう、実体ではなくパス文字列を正規化して比較する
    resolved = Path(root / relative_path).resolve()
    if not resolved.is_relative_to(root):
        raise UnsafeBasemapPath(f"Invalid basemap path: {relative_path!r}")
    return relative_path
