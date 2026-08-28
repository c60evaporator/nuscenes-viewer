import io
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.converters.geometry import to_geojson_feature_collection
from app.converters.map import MapConverter
from app.dependencies import CurrentDataset, get_db
from app.repositories.dataset import MapSetRepository
from app.repositories.map import MapRepository
from app.schemas.common import PaginatedResponse
from app.schemas.map import GeoJSONFeatureCollection, MapLayer, MapMetaResponse
from app.lib.paths import UnsafeDataPath
from app.lib.storage import read_file

router = APIRouter(tags=["maps"])

# マップは map_set に属し、dataset は map_set を参照する（未紐付け = NULL もありうる）。
# そのため maps 系は必ず dataset_id（get_dataset 依存）を受け取り、その dataset が
# 参照する map_set にスコープする。
_NO_MAP_SET = "このデータセットにはマップセットが紐付いていません"
_NO_LOCATION_MAP = "この location のマップは登録されていません"
_NO_BASEMAP_IMAGE = "この location の basemap 画像が登録されていません"


# ── MapMeta ───────────────────────────────────────────────────────────────────

@router.get("/maps", response_model=PaginatedResponse[MapMetaResponse])
async def list_maps(
    dataset: CurrentDataset,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """マップ一覧。マップ未紐付けのデータセットでは空リスト（404 にはしない）。"""
    if dataset.map_set_id is None:
        return PaginatedResponse(total=0, limit=limit, offset=offset, items=[])

    total, maps = await MapRepository(db).get_all_maps(dataset.map_set_id, limit, offset)
    return PaginatedResponse(
        total=total, limit=limit, offset=offset,
        items=[MapConverter.to_response(m) for m in maps],
    )


@router.get("/maps/{token}", response_model=MapMetaResponse)
async def get_map(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    if dataset.map_set_id is None:
        raise HTTPException(status_code=404, detail=_NO_MAP_SET)

    m = await MapRepository(db).get_map_by_token(dataset.map_set_id, token)
    if not m:
        raise HTTPException(status_code=404, detail="Map not found")
    return MapConverter.to_response(m)


# ── GeoJSON Layer ─────────────────────────────────────────────────────────────

@router.get("/maps/{token}/geojson", response_model=GeoJSONFeatureCollection)
async def get_map_geojson(
    token: str,
    dataset: CurrentDataset,
    layer: MapLayer = Query(..., description="取得するレイヤー名"),
    db: AsyncSession = Depends(get_db),
):
    if dataset.map_set_id is None:
        raise HTTPException(status_code=404, detail=_NO_MAP_SET)

    repo = MapRepository(db)
    m = await repo.get_map_by_token(dataset.map_set_id, token)
    if not m:
        raise HTTPException(status_code=404, detail="Map not found")

    features = await repo.get_layer_features(dataset.map_set_id, m.location, layer)
    return to_geojson_feature_collection(features, layer_name=layer.value)


# ── Basemap PNG ───────────────────────────────────────────────────────────────

# 配信元のファイルは map_meta.basemap_path（map_set ごとに別ファイルを指しうる）。
# basemap_path は map_set.dataroot からの相対パスなので、キーは必ず
# (dataroot, basemap_path) の組にする。パスだけをキーにすると、別々のルートに
# 置かれた同名ファイル（nuScenes 標準の maps/<hash>.png は複数ルートで同名になる）
# を取り違えて配信してしまう。同じルートの同じパスならキャッシュは共有される。
_basemap_cache: dict[tuple[str, str], bytes] = {}


def _process_basemap(dataroot: str, basemap_path: str) -> bytes:
    data = read_file(dataroot, basemap_path)
    Image.MAX_IMAGE_PIXELS = None  # trusted local files from NuScenes dataset
    img = Image.open(io.BytesIO(data))
    img.thumbnail((4096, 4096), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


@router.get("/maps/{location}/basemap")
async def get_map_basemap(
    location: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    if not re.match(r'^[a-zA-Z0-9_-]+$', location):
        raise HTTPException(status_code=400, detail="Invalid location name")
    if dataset.map_set_id is None:
        raise HTTPException(status_code=404, detail=_NO_MAP_SET)

    repo = MapRepository(db)
    if not await repo.has_location(dataset.map_set_id, location):
        raise HTTPException(status_code=404, detail=_NO_LOCATION_MAP)

    basemap_path = await repo.get_basemap_path(dataset.map_set_id, location)
    if not basemap_path:
        raise HTTPException(status_code=404, detail=_NO_BASEMAP_IMAGE)

    # basemap は dataset ではなく map_set のルート基準（共有時に壊れないように）
    map_set = await MapSetRepository(db).get_by_id(dataset.map_set_id)
    if map_set is None:
        raise HTTPException(status_code=404, detail=_NO_MAP_SET)

    cache_key = (map_set.dataroot, basemap_path)
    if cache_key not in _basemap_cache:
        try:
            # パスは DB 由来だが、配信時にもデータルート外を指していないことを確認する
            # （検証は _process_basemap → read_file → resolve_data_path の中で行われる）
            _basemap_cache[cache_key] = _process_basemap(map_set.dataroot, basemap_path)
        except UnsafeDataPath:
            raise HTTPException(status_code=404, detail="Basemap not found")
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Basemap not found")

    return StreamingResponse(
        io.BytesIO(_basemap_cache[cache_key]),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )
