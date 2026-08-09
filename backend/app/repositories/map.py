from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.map import (
    CarparkArea,
    DrivableArea,
    Lane,
    LaneConnector,
    LaneDivider,
    MapMeta,
    PedCrossing,
    RoadBlock,
    RoadDivider,
    RoadSegment,
    StopLine,
    TrafficLight,
    Walkway,
)
from app.schemas.map import MapLayer

_LAYER_MODEL: dict[MapLayer, Any] = {
    MapLayer.drivable_area:  DrivableArea,
    MapLayer.road_segment:   RoadSegment,
    MapLayer.road_block:     RoadBlock,
    MapLayer.lane:           Lane,
    MapLayer.lane_connector: LaneConnector,
    MapLayer.carpark_area:   CarparkArea,
    MapLayer.stop_line:      StopLine,
    MapLayer.ped_crossing:   PedCrossing,
    MapLayer.walkway:        Walkway,
    MapLayer.road_divider:   RoadDivider,
    MapLayer.lane_divider:   LaneDivider,
    MapLayer.traffic_light:  TrafficLight,
}


class MapRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── MapMeta ───────────────────────────────────────────────────────────────

    async def get_all_maps(
        self, map_set_id: str, limit: int, offset: int
    ) -> tuple[int, list[MapMeta]]:
        """指定 map_set のマップ一覧（他 map_set のマップは返さない）。"""
        total = (await self.db.execute(
            select(func.count()).select_from(MapMeta)
            .where(MapMeta.map_set_id == map_set_id)
        )).scalar_one()
        result = await self.db.execute(
            select(MapMeta)
            .where(MapMeta.map_set_id == map_set_id)
            .order_by(MapMeta.location).limit(limit).offset(offset)
        )
        return total, list(result.scalars().all())

    async def get_map_by_token(self, map_set_id: str, token: str) -> MapMeta | None:
        result = await self.db.execute(
            select(MapMeta).where(
                MapMeta.token == token,
                MapMeta.map_set_id == map_set_id,
            )
        )
        return result.scalar_one_or_none()

    async def has_location(self, map_set_id: str, location: str) -> bool:
        """指定 map_set にその location の map_meta があるか."""
        result = await self.db.execute(
            select(MapMeta.token).where(
                MapMeta.map_set_id == map_set_id,
                MapMeta.location == location,
            ).limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def get_basemap_path(self, map_set_id: str, location: str) -> str | None:
        """指定 map_set / location の basemap 画像パス（未登録なら None）.

        map_meta 行自体が無い場合も None を返すため、呼び出し側は
        has_location() と組み合わせて「マップ未登録」と「basemap 未登録」を区別する。
        """
        return await self.db.scalar(
            select(MapMeta.basemap_path).where(
                MapMeta.map_set_id == map_set_id,
                MapMeta.location == location,
            ).limit(1)
        )

    # ── Layer Features ────────────────────────────────────────────────────────

    async def get_layer_features(
        self, map_set_id: str, location: str, layer: MapLayer
    ) -> list[Any]:
        """指定 map_set・ロケーションの特定レイヤーの全フィーチャーを返す。"""
        model = _LAYER_MODEL[layer]
        query = select(model).where(
            model.location == location,
            model.map_set_id == map_set_id,
        )
        if layer == MapLayer.traffic_light:
            query = query.options(selectinload(TrafficLight.line))
        result = await self.db.execute(query)
        return list(result.scalars().all())
