"""dataset ↔ map_set の紐付け／解除ロジック.

CLI（scripts/link_map_set.py, scripts/import_nuscenes.py, scripts/import_nuscenes_map.py）
から共用する唯一の実装。FastAPI に依存させないため、失敗は HTTPException ではなく
MapSetLinkError で通知し、CLI 側で sys.exit(1) に変換する。

location 整合性:
    dataset 側の location は logs.location（＝インポート済みデータ）から取る。
    まだインポートしていない段階で検証したい場合（import_nuscenes.py の事前チェック）は
    required_locations に log.json 由来の集合を渡す。
    map_set 側の location は map_meta.location から取る。
"""
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.map_set import MapSet
from app.repositories.dataset import DatasetRepository
from app.repositories.scene_import import SceneImportRepository


class MapSetLinkError(Exception):
    """紐付けを中断すべき状態（既存紐付けあり／location 不足など）."""


@dataclass(frozen=True)
class LocationCoverage:
    """dataset の location を map_set がどれだけカバーしているか."""

    required:  frozenset[str]   # dataset 側の location
    available: frozenset[str]   # map_set 側の location

    @property
    def missing(self) -> list[str]:
        return sorted(self.required - self.available)

    @property
    def covered(self) -> int:
        return len(self.required & self.available)

    @property
    def total(self) -> int:
        return len(self.required)

    def summary(self) -> str:
        return f"カバーされる location: {self.covered}/{self.total}"


async def get_map_set_locations(db: AsyncSession, map_set_id: str) -> set[str]:
    """map_set の map_meta に存在する location の集合."""
    return await SceneImportRepository(db).get_map_locations(map_set_id)


async def check_coverage(
    db: AsyncSession,
    *,
    map_set_id: str,
    required_locations: set[str],
) -> LocationCoverage:
    available = await get_map_set_locations(db, map_set_id)
    return LocationCoverage(
        required=frozenset(required_locations),
        available=frozenset(available),
    )


async def link_map_set(
    db: AsyncSession,
    *,
    dataset: Dataset,
    map_set: MapSet,
    force: bool = False,
    allow_missing_locations: bool = False,
    required_locations: set[str] | None = None,
) -> LocationCoverage:
    """dataset に map_set を紐付ける（commit は呼び出し側）.

    - 既に別の map_set が紐付いている場合は force=True のときのみ上書きする
    - location が不足している場合は allow_missing_locations=True のときのみ続行する
    - required_locations 未指定なら logs.location から取得する
      （インポート前は log.json 由来の集合を渡す）
    """
    if (
        dataset.map_set_id is not None
        and dataset.map_set_id != map_set.id
        and not force
    ):
        raise MapSetLinkError(
            f"dataset '{dataset.name}' には既に別の map_set が紐付いています"
            f"（map_set_id={dataset.map_set_id}）。上書きするには --force を付けてください。"
        )

    if required_locations is None:
        required_locations = await DatasetRepository(db).get_log_locations(dataset.id)

    coverage = await check_coverage(
        db, map_set_id=map_set.id, required_locations=required_locations
    )
    if coverage.missing and not allow_missing_locations:
        raise MapSetLinkError(
            f"map_set '{map_set.name}' に存在しない location があります: "
            f"{', '.join(coverage.missing)}"
            "（無視して紐付けるには --allow-missing-locations を付けてください）"
        )

    dataset.map_set_id = map_set.id
    return coverage


async def detach_map_set(db: AsyncSession, dataset: Dataset) -> None:
    """dataset の map_set 紐付けを解除する（commit は呼び出し側）."""
    dataset.map_set_id = None
