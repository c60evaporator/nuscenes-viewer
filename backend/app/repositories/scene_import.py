"""scene インポート（POST /scenes/import）バリデーション用の参照クエリ."""
from sqlalchemy import distinct, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.map import MapMeta
from app.models.sensor import Sensor

# IN 句のチャンクサイズ（asyncpg のパラメータ上限 32767 に対する余裕値）
_IN_CHUNK = 10000


class SceneImportRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_map_locations(self, map_set_id: str) -> set[str]:
        """指定 map_set の map_meta に存在する location の集合.

        マップは dataset ではなく map_set に属するため、dataset ではなく
        その dataset が参照する map_set でスコープする。
        """
        result = await self.db.execute(
            select(distinct(MapMeta.location)).where(MapMeta.map_set_id == map_set_id)
        )
        return set(result.scalars().all())

    async def get_sensor_tokens(self, dataset_id: str) -> set[str]:
        """指定データセットの sensors に存在する token の集合（nuScenes 固定 12 件）."""
        result = await self.db.execute(
            select(Sensor.token).where(Sensor.dataset_id == dataset_id)
        )
        return set(result.scalars().all())

    async def get_existing_tokens(
        self, model, tokens: list[str], dataset_id: str
    ) -> set[str]:
        """指定 token のうち、model のテーブルに既に存在するものを返す（データセット内）.

        calibrated_sensor / log の dedup 判定と、
        scene / sample / sample_data / ego_pose の重複検出に共用する。
        token は名前空間化済み（DB 上の値）である前提。
        """
        existing: set[str] = set()
        for i in range(0, len(tokens), _IN_CHUNK):
            chunk = tokens[i : i + _IN_CHUNK]
            result = await self.db.execute(
                select(model.token).where(
                    model.token.in_(chunk),
                    model.dataset_id == dataset_id,
                )
            )
            existing.update(result.scalars().all())
        return existing
