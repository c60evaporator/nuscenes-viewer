"""MapMeta モデル → API スキーマの変換."""
from app.core.app_config import get_map_origins
from app.models.map import MapMeta
from app.schemas.map import MapMetaResponse


class MapConverter:
    @staticmethod
    def to_response(meta: MapMeta) -> MapMetaResponse:
        """MapMeta を API レスポンスに変換する.

        GPS 原点（origin_lat / origin_lon）の正は backend/config/settings.yml の
        map_origins。DB カラムは持たず、レスポンス生成時にここで解決する。
        settings.yml に該当 location が無い場合は両方 None を返す。
        """
        origin = get_map_origins().get(meta.location)
        return MapMetaResponse(
            token=meta.token,
            location=meta.location,
            version=meta.version,
            canvas_edge=meta.canvas_edge,
            origin_lat=origin[0] if origin else None,
            origin_lon=origin[1] if origin else None,
        )
