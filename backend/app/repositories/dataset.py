"""datasets / map_sets テーブルへの DB アクセス.

インポートスクリプト（json_conversion / scripts）とサービス層の双方から使う。

削除について:
    `DELETE FROM datasets` の ON DELETE CASCADE には頼れない。
    scenes.log_token / sample_data.calibrated_sensor_token / instances.category_token
    などの RESTRICT FK は即時評価されるため、親（datasets）から一括で
    CASCADE させると RESTRICT 違反で失敗する。
    そのため delete_cascade() では子 → 親の順で明示的に DELETE する。
"""
import uuid

from sqlalchemy import delete, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.annotation import Attribute, Category, Instance, SampleAnnotation, Visibility
from app.models.annotation_edit import AnnotationEdit, InstanceEdit
from app.models.dataset import Dataset
from app.models.map import (
    CarparkArea,
    DrivableArea,
    Lane,
    LaneConnector,
    LaneDivider,
    MapLine,
    MapMeta,
    MapPolygon,
    PedCrossing,
    RoadBlock,
    RoadDivider,
    RoadSegment,
    StopLine,
    TrafficLight,
    Walkway,
)
from app.models.map_set import MapSet
from app.models.scene import Log, Sample, Scene
from app.models.sensor import CalibratedSensor, EgoPose, SampleData, Sensor

# 子 → 親の削除順（FK 制約を満たす順序）
_DATASET_DELETE_ORDER = (
    AnnotationEdit,      # sample_annotations / samples を参照
    InstanceEdit,
    SampleAnnotation,    # annotation_attributes は CASCADE で消える
    SampleData,
    Sample,
    Scene,
    Instance,            # categories を RESTRICT 参照
    Log,
    EgoPose,             # sample_data から RESTRICT 参照されていた
    CalibratedSensor,
    Sensor,              # calibrated_sensors から RESTRICT 参照されていた
    Category,
    Attribute,           # annotation_attributes から RESTRICT 参照されていた
    Visibility,
)

_MAP_SET_DELETE_ORDER = (
    TrafficLight,
    CarparkArea,
    StopLine,
    PedCrossing,
    Walkway,
    RoadDivider,
    LaneDivider,
    Lane,
    LaneConnector,
    RoadBlock,
    RoadSegment,
    DrivableArea,
    MapLine,
    MapPolygon,
    MapMeta,
)


class MapSetRepository:
    """map_sets テーブルへの CRUD."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, map_set_id: str) -> MapSet | None:
        result = await self.db.execute(select(MapSet).where(MapSet.id == map_set_id))
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> MapSet | None:
        result = await self.db.execute(select(MapSet).where(MapSet.name == name))
        return result.scalar_one_or_none()

    async def get_all(self, limit: int, offset: int) -> tuple[int, list[MapSet]]:
        total = await self.db.scalar(select(func.count()).select_from(MapSet)) or 0
        result = await self.db.execute(
            select(MapSet).order_by(MapSet.name).limit(limit).offset(offset)
        )
        return total, list(result.scalars().all())

    async def create(
        self,
        *,
        name: str,
        dataroot: str,
        source: str = "nuscenes",
        version: str | None = None,
        description: str | None = None,
    ) -> MapSet:
        """dataroot は DATA_ROOT からの相対パス（必須。呼び出し側が必ず決める）."""
        map_set = MapSet(
            id=str(uuid.uuid4()),
            name=name,
            dataroot=dataroot,
            source=source,
            version=version,
            description=description,
        )
        self.db.add(map_set)
        await self.db.flush()
        return map_set

    async def delete_cascade(self, map_set_id: str) -> dict[str, int]:
        """map_set 配下のマップレコードを子 → 親の順に削除し、map_sets 行も消す.

        この map_set を参照する datasets が残っている場合は FK(RESTRICT) で失敗する。
        """
        counts: dict[str, int] = {}
        for model in _MAP_SET_DELETE_ORDER:
            result = await self.db.execute(
                delete(model).where(model.map_set_id == map_set_id)
            )
            counts[model.__tablename__] = result.rowcount
        result = await self.db.execute(delete(MapSet).where(MapSet.id == map_set_id))
        counts["map_sets"] = result.rowcount
        return counts


class DatasetRepository:
    """datasets テーブルへの CRUD."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, dataset_id: str) -> Dataset | None:
        result = await self.db.execute(select(Dataset).where(Dataset.id == dataset_id))
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> Dataset | None:
        result = await self.db.execute(select(Dataset).where(Dataset.name == name))
        return result.scalar_one_or_none()

    async def get_all(
        self, limit: int, offset: int
    ) -> tuple[int, list[tuple[Dataset, str | None]]]:
        """(total, [(Dataset, map_set_name), ...]) を返す.

        map_set_id は NULL（マップ未紐付け）がありうるため outerjoin する。
        """
        total = await self.db.scalar(select(func.count()).select_from(Dataset)) or 0
        result = await self.db.execute(
            select(Dataset, MapSet.name)
            .outerjoin(MapSet, Dataset.map_set_id == MapSet.id)
            .order_by(Dataset.name)
            .limit(limit)
            .offset(offset)
        )
        return total, [(ds, name) for ds, name in result.all()]

    async def get_map_set_name(self, dataset: Dataset) -> str | None:
        """dataset に紐づく map_set の名前（未紐付けなら None）."""
        if dataset.map_set_id is None:
            return None
        return await self.db.scalar(
            select(MapSet.name).where(MapSet.id == dataset.map_set_id)
        )

    async def get_log_locations(self, dataset_id: str) -> set[str]:
        """このデータセットの logs に現れる location の集合."""
        result = await self.db.execute(
            select(distinct(Log.location)).where(Log.dataset_id == dataset_id)
        )
        return set(result.scalars().all())

    # ── 統計（GET /datasets/{id}/stats 用） ──────────────────────────────────
    # どのカウントも (dataset_id) の btree で index-only scan になる。
    # sample_data / ego_poses（trainval で各 263 万行）は仕様に含まれないので数えない。

    async def count_rows(self, model, dataset_id: str) -> int:
        """dataset に属する行数（dataset_id カラムを持つモデル用）."""
        return (await self.db.execute(
            select(func.count()).select_from(model).where(model.dataset_id == dataset_id)
        )).scalar_one()

    async def get_annotation_edit_counts(
        self, dataset_id: str
    ) -> dict[str, tuple[int, int]]:
        """{edit_type: (行数, base_token の異なり数)} を 1 クエリで返す.

        delete は「同じ base_token を複数回消しても 1 件」として数える必要があるため
        異なり数を使う（SQL の COUNT(DISTINCT ...) は NULL を無視するので、
        AnnotationRepository.get_all の `if e.base_token` と同じ結果になる）。
        """
        result = await self.db.execute(
            select(
                AnnotationEdit.edit_type,
                func.count(),
                func.count(distinct(AnnotationEdit.base_token)),
            )
            .where(AnnotationEdit.dataset_id == dataset_id)
            .group_by(AnnotationEdit.edit_type)
        )
        return {row[0]: (row[1], row[2]) for row in result.all()}

    async def get_sensor_channels(self, dataset_id: str) -> list[str]:
        """このデータセットの sensors に現れる channel（SensorRepository と同じ並び）."""
        result = await self.db.execute(
            select(distinct(Sensor.channel))
            .where(Sensor.dataset_id == dataset_id)
            .order_by(Sensor.channel)
        )
        return list(result.scalars().all())

    async def create(
        self,
        *,
        name: str,
        dataroot: str,
        map_set_id: str | None = None,
        dataset_type: str = "nuscenes",
        version: str | None = None,
        description: str | None = None,
    ) -> Dataset:
        """dataroot は DATA_ROOT からの相対パス（必須。呼び出し側が必ず決める）."""
        dataset = Dataset(
            id=str(uuid.uuid4()),
            name=name,
            dataset_type=dataset_type,
            version=version,
            dataroot=dataroot,
            description=description,
            map_set_id=map_set_id,
        )
        self.db.add(dataset)
        await self.db.flush()
        return dataset

    async def delete_cascade(self, dataset_id: str) -> dict[str, int]:
        """dataset 配下の全レコードを子 → 親の順に削除し、datasets 行も消す."""
        counts: dict[str, int] = {}
        for model in _DATASET_DELETE_ORDER:
            result = await self.db.execute(
                delete(model).where(model.dataset_id == dataset_id)
            )
            counts[model.__tablename__] = result.rowcount
        result = await self.db.execute(delete(Dataset).where(Dataset.id == dataset_id))
        counts["datasets"] = result.rowcount
        return counts
