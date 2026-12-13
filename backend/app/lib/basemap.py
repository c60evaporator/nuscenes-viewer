"""basemap 画像（マップの下敷き PNG）のパス解決.

basemap の配信元は `map_meta.basemap_path`（DB）であり、ここはその値を
**投入時に決める**ためのユーティリティを持つ。

basemap_path は **map_set.dataroot からの相対パス**として保存する
（DATA_ROOT からの相対ではない）。map_set は複数 dataset から共有されるため、
dataset.dataroot を基点にすると共有した瞬間に片方が 404 になる。

配信時のパス検証は app/lib/paths.py に集約した（旧 assert_within_dataroot）。
"""
import logging

from app.lib.storage import file_exists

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


def resolve_basemap_path(map_set_root: str, location: str) -> str | None:
    """location に対応する basemap 画像の相対パスを返す（見つからなければ None）.

    map_set_root: map_sets.dataroot（DATA_ROOT からの相対パス。例: 'nuscenes', 'maps1'）
    戻り値は map_set_root からの相対パスで、そのまま map_meta.basemap_path になる。

    探索順:
      1. maps/{location}.png            … CARLA など独自マップの慣例
      2. 上記の nuScenes 対応表          … 標準 4 ロケーション
      3. maps/basemap/{location}.png    … map expansion 同梱のカラー basemap

    実在するファイルのみを返す（DB に配信できないパスを入れないため）。
    実在確認は storage.file_exists 経由なので、ローカルの実体を持たない
    aws 環境でも S3 を見て解決できる。
    """
    candidates = [f"maps/{location}.png"]
    known = NUSCENES_SEMANTIC_PRIOR_BASEMAPS.get(location)
    if known:
        candidates.append(known)
    candidates.append(f"maps/basemap/{location}.png")

    for rel in candidates:
        if file_exists(map_set_root, rel):
            return rel

    logger.warning(
        "[%s] basemap 画像が見つかりません（map_set_root=%s, 探索: %s）。basemap_path は NULL にします。",
        location, map_set_root, ", ".join(candidates),
    )
    return None
