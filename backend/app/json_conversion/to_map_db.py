"""NuScenes Map expansion JSON → PostgreSQL/PostGIS インポーター。

各ロケーション（boston-seaport 等）の JSON ファイルを読み込み、
FK 制約の順序に従って DB に投入する。既存レコードはスキップ（冪等）。

全レコードは map_set（マップ一式の単位）に属する。token は
uuid5(map_set_id, 元token) で名前空間化し、元 token は source_token に残す
（同じマップを別 map_set として二重投入しても衝突しないようにするため）。
マップ実体を指さない node_token（lane_divider_segments 内等）は DB 上に対応する
行が無い補助情報のため変換しない。
"""
import json
import logging
import time
import io

from geoalchemy2.shape import from_shape
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.converters.geometry import local_to_wgs84
from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.json_conversion.schemas_mapexpansion import (
    MapExpansion,
    Hole,
    Polygon as PolygonS,
)
from app.json_conversion.tokens import TokenMapper, make_token_mapper, map_token_list
from app.lib.basemap import resolve_basemap_path
from app.lib.paths import resolve_data_path
from app.models.map import (
    MapMeta,
    MapPolygon,
    MapLine,
    DrivableArea,
    RoadSegment,
    RoadBlock,
    Lane,
    LaneConnector,
    LaneDivider,
    RoadDivider,
    PedCrossing,
    Walkway,
    StopLine,
    CarparkArea,
    TrafficLight,
)
from app.lib.storage import read_file

logger = logging.getLogger(__name__)

_ASYNCPG_MAX_PARAMS = 32767


# ── ヘルパー：バルク INSERT ───────────────────────────────────────────────────

async def _upsert_ignore(db: AsyncSession, model, rows: list[dict]) -> int:
    """bulk INSERT ... ON CONFLICT (token) DO NOTHING。asyncpg 上限対応済み。"""
    if not rows:
        return 0
    n_cols = len(rows[0])
    chunk_size = max(1, _ASYNCPG_MAX_PARAMS // n_cols)
    total = 0
    for i in range(0, len(rows), chunk_size):
        chunk = rows[i : i + chunk_size]
        stmt = pg_insert(model).values(chunk).on_conflict_do_nothing(index_elements=["token"])
        result = await db.execute(stmt)
        total += result.rowcount
    return total


# ── ヘルパー：ジオメトリ構築 ──────────────────────────────────────────────────

def _wkb(shape, srid: int = 4326):
    """Shapely geometry → GeoAlchemy2 WKBElement。"""
    return from_shape(shape, srid=srid)


def _coords(tokens: list, node_map: dict[str, tuple[float, float]], location: str) -> list[tuple[float, float]]:
    """ノードトークンリスト → WGS84 座標リスト [(lon, lat), ...]。"""
    result = []
    for t in tokens:
        key = str(t)
        if key in node_map:
            result.append(local_to_wgs84(*node_map[key], location))
    return result


def _build_polygon(
    exterior_tokens: list,
    holes: list[Hole],
    node_map: dict[str, tuple[float, float]],
    location: str,
) -> Polygon | None:
    """Pydantic Polygon スキーマ → Shapely Polygon（穴あり対応）。"""
    ext = _coords(exterior_tokens, node_map, location)
    if len(ext) < 3:
        return None
    inner = [_coords(h.node_tokens, node_map, location) for h in holes]
    try:
        shape = Polygon(ext, [r for r in inner if len(r) >= 3])
        if not shape.is_valid:
            shape = shape.buffer(0)  # 自己交差修正
        return shape if shape.is_valid else None
    except Exception:
        return None


def _build_multipolygon_wkb(poly_schema: PolygonS, node_map: dict, location: str):
    """Polygon スキーマ → MULTIPOLYGON WKBElement（MapPolygon 用）。"""
    shape = _build_polygon(poly_schema.exterior_node_tokens, poly_schema.holes, node_map, location)
    if shape is None:
        return None
    return _wkb(MultiPolygon([shape]))


def _build_polygon_wkb(poly_schema: PolygonS, node_map: dict, location: str):
    """Polygon スキーマ → POLYGON WKBElement（RoadSegment 等の denormalized geom 用）。"""
    shape = _build_polygon(poly_schema.exterior_node_tokens, poly_schema.holes, node_map, location)
    return _wkb(shape) if shape else None


def _build_linestring_wkb(node_tokens: list, node_map: dict, location: str):
    """ノードトークンリスト → LINESTRING WKBElement。"""
    coords = _coords(node_tokens, node_map, location)
    if len(coords) < 2:
        return None
    try:
        return _wkb(LineString(coords))
    except Exception:
        return None


def _build_point_wkb(x: float, y: float, location: str):
    """ローカル座標 (x, y) → POINT WKBElement。"""
    lon, lat = local_to_wgs84(x, y, location)
    return _wkb(Point(lon, lat))


# ── エンティティ別インポート関数 ──────────────────────────────────────────────

async def _import_map_meta(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    db: AsyncSession,
    map_set_root: str,
) -> None:
    # map_meta は JSON に token を持たないため、location から生成する（source_token なし）
    # basemap_path は GET /maps/{location}/basemap の配信元。map expansion JSON には
    # 含まれないため、map_set のルートを探索して解決する（見つからなければ NULL のまま）。
    # 保存する値は map_set.dataroot からの相対パス（DATA_ROOT 相対ではない）
    row = {
        "token": mapper(f"map-meta:{location}"),
        "map_set_id": map_set_id,
        "source_token": None,
        "location": location,
        "version": data.version,
        "canvas_edge": list(data.canvas_edge),
        "basemap_path": resolve_basemap_path(map_set_root, location),
    }
    n = await _upsert_ignore(db, MapMeta, [row])
    logger.info("[%s] map_meta: %d inserted", location, n)


async def _import_map_polygons(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    node_map: dict[str, tuple[float, float]],
    db: AsyncSession,
) -> dict[str, Polygon | None]:
    """MapPolygon を挿入し、元token → Shapely Polygon のキャッシュを返す。

    キャッシュのキーは JSON 上の元 token（他エンティティが元 token で参照するため）。
    """
    rows = []
    geom_cache: dict[str, Polygon | None] = {}
    skipped = 0

    for p in data.polygon:
        if p.token is None:
            skipped += 1
            continue
        token = str(p.token)
        shape = _build_polygon(p.exterior_node_tokens, p.holes, node_map, location)
        geom_cache[token] = shape
        geom_wkb = _wkb(MultiPolygon([shape])) if shape else None
        rows.append({
            "token": mapper(token),
            "map_set_id": map_set_id,
            "source_token": token,
            "location": location,
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, MapPolygon, rows)
    logger.info("[%s] map_polygons: %d inserted (skipped null-token: %d)", location, n, skipped)
    return geom_cache


async def _import_map_lines(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    node_map: dict[str, tuple[float, float]],
    db: AsyncSession,
) -> dict[str, LineString | None]:
    """MapLine を挿入し、元token → Shapely LineString のキャッシュを返す。"""
    rows = []
    geom_cache: dict[str, LineString | None] = {}

    for ln in data.line:
        token = str(ln.token)
        coords = _coords(ln.node_tokens, node_map, location)
        shape = LineString(coords) if len(coords) >= 2 else None
        geom_cache[token] = shape
        geom_wkb = _wkb(shape) if shape else None
        rows.append({
            "token": mapper(token),
            "map_set_id": map_set_id,
            "source_token": token,
            "location": location,
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, MapLine, rows)
    logger.info("[%s] map_lines: %d inserted", location, n)
    return geom_cache


async def _import_drivable_areas(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    geom_cache: dict[str, Polygon | None],
    db: AsyncSession,
) -> None:
    rows = []
    for da in data.drivable_area:
        valid_tokens = [str(t) for t in da.polygon_tokens if t is not None]
        shapes = [geom_cache[t] for t in valid_tokens if t in geom_cache and geom_cache[t]]
        geom_wkb = _wkb(MultiPolygon(shapes)) if shapes else None
        rows.append({
            "token": mapper(str(da.token)),
            "map_set_id": map_set_id,
            "source_token": str(da.token),
            "location": location,
            # map_polygons 行を指す参照リストなので名前空間化する
            "polygon_tokens": map_token_list(mapper, valid_tokens),
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, DrivableArea, rows)
    logger.info("[%s] drivable_areas: %d inserted", location, n)


async def _import_road_segments(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    polygon_schema_map: dict[str, PolygonS],
    geom_cache: dict[str, Polygon | None],
    node_map: dict[str, tuple[float, float]],
    db: AsyncSession,
) -> None:
    rows = []
    for rs in data.road_segment:
        pt = str(rs.polygon_token)
        poly_schema = polygon_schema_map.get(pt)
        geom_wkb = _build_polygon_wkb(poly_schema, node_map, location) if poly_schema else None
        rows.append({
            "token": mapper(str(rs.token)),
            "map_set_id": map_set_id,
            "source_token": str(rs.token),
            "location": location,
            "polygon_token": mapper(pt),
            "is_intersection": rs.is_intersection,
            "drivable_area_token": mapper(str(rs.drivable_area_token)) if rs.drivable_area_token else None,
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, RoadSegment, rows)
    logger.info("[%s] road_segments: %d inserted", location, n)


async def _import_road_blocks(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    polygon_schema_map: dict[str, PolygonS],
    node_map: dict[str, tuple[float, float]],
    db: AsyncSession,
) -> set[str]:
    """RoadBlock を挿入し、挿入済みトークン（元token）のセットを返す。

    polygon_token が null の road_block はスキップ（Singapore の一部マップ）。
    後続の stop_lines 等がこのセットを使って存在しない FK を NULL に落とす。
    """
    rows = []
    skipped = 0
    inserted_tokens: set[str] = set()
    for rb in data.road_block:
        if rb.polygon_token is None:
            skipped += 1
            continue
        pt = str(rb.polygon_token)
        poly_schema = polygon_schema_map.get(pt)
        geom_wkb = _build_polygon_wkb(poly_schema, node_map, location) if poly_schema else None
        token = str(rb.token)
        inserted_tokens.add(token)
        rows.append({
            "token": mapper(token),
            "map_set_id": map_set_id,
            "source_token": token,
            "location": location,
            "polygon_token": mapper(pt),
            "from_edge_line_token": mapper(str(rb.from_edge_line_token)) if rb.from_edge_line_token else None,
            "to_edge_line_token": mapper(str(rb.to_edge_line_token)) if rb.to_edge_line_token else None,
            "road_segment_token": mapper(str(rb.road_segment_token)),
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, RoadBlock, rows)
    logger.info("[%s] road_blocks: %d inserted (skipped null polygon: %d)", location, n, skipped)
    return inserted_tokens


async def _import_lanes(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    polygon_schema_map: dict[str, PolygonS],
    node_map: dict[str, tuple[float, float]],
    db: AsyncSession,
) -> None:
    # arcline_path_3: dict[UUID, list[DubinsPath]]
    arcline_map = {str(k): [p.model_dump(mode="json") for p in paths] for k, paths in data.arcline_path_3.items()}
    # connectivity: dict[UUID, Connectivity]
    conn_map = {str(k): v for k, v in data.connectivity.items()}

    rows = []
    for ln in data.lane:
        token = str(ln.token)
        pt = str(ln.polygon_token)
        poly_schema = polygon_schema_map.get(pt)
        geom_wkb = _build_polygon_wkb(poly_schema, node_map, location) if poly_schema else None
        conn = conn_map.get(token)
        rows.append({
            "token": mapper(token),
            "map_set_id": map_set_id,
            "source_token": token,
            "location": location,
            "polygon_token": mapper(pt),
            "lane_type": ln.lane_type,
            "from_edge_line_token": mapper(str(ln.from_edge_line_token)) if ln.from_edge_line_token else None,
            "to_edge_line_token": mapper(str(ln.to_edge_line_token)) if ln.to_edge_line_token else None,
            # node_token は DB 上に対応行が無い補助情報のため変換しない
            "left_lane_divider_segments": [
                {"node_token": str(s.node_token), "segment_type": s.segment_type}
                for s in ln.left_lane_divider_segments
            ],
            "right_lane_divider_segments": [
                {"node_token": str(s.node_token), "segment_type": s.segment_type}
                for s in ln.right_lane_divider_segments
            ],
            "arcline_path": arcline_map.get(token, []),
            # lanes / lane_connectors 行を指す参照リストなので名前空間化する
            "incoming_tokens": map_token_list(mapper, conn.incoming) if conn else [],
            "outgoing_tokens": map_token_list(mapper, conn.outgoing) if conn else [],
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, Lane, rows)
    logger.info("[%s] lanes: %d inserted", location, n)


async def _import_lane_connectors(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    polygon_schema_map: dict[str, PolygonS],
    node_map: dict[str, tuple[float, float]],
    db: AsyncSession,
) -> None:
    arcline_map = {str(k): [p.model_dump(mode="json") for p in paths] for k, paths in data.arcline_path_3.items()}
    conn_map = {str(k): v for k, v in data.connectivity.items()}

    rows = []
    for lc in data.lane_connector:
        token = str(lc.token)
        pt = str(lc.polygon_token) if lc.polygon_token else None
        poly_schema = polygon_schema_map.get(pt) if pt else None
        geom_wkb = _build_polygon_wkb(poly_schema, node_map, location) if poly_schema else None
        conn = conn_map.get(token)
        rows.append({
            "token": mapper(token),
            "map_set_id": map_set_id,
            "source_token": token,
            "location": location,
            "polygon_token": mapper(pt) if pt else None,
            "arcline_path": arcline_map.get(token, []),
            # lanes / lane_connectors 行を指す参照リストなので名前空間化する
            "incoming_tokens": map_token_list(mapper, conn.incoming) if conn else [],
            "outgoing_tokens": map_token_list(mapper, conn.outgoing) if conn else [],
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, LaneConnector, rows)
    logger.info("[%s] lane_connectors: %d inserted", location, n)


async def _import_lane_dividers(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    line_geom_cache: dict[str, LineString | None],
    db: AsyncSession,
) -> None:
    rows = []
    for ld in data.lane_divider:
        token = str(ld.token)
        lt = str(ld.line_token)
        shape = line_geom_cache.get(lt)
        rows.append({
            "token": mapper(token),
            "map_set_id": map_set_id,
            "source_token": token,
            "location": location,
            "line_token": mapper(lt),
            # node_token は DB 上に対応行が無い補助情報のため変換しない
            "lane_divider_segments": [
                {"node_token": str(s.node_token), "segment_type": s.segment_type}
                for s in ld.lane_divider_segments
            ],
            "geom": _wkb(shape) if shape else None,
        })

    n = await _upsert_ignore(db, LaneDivider, rows)
    logger.info("[%s] lane_dividers: %d inserted", location, n)


async def _import_road_dividers(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    line_geom_cache: dict[str, LineString | None],
    db: AsyncSession,
) -> None:
    rows = []
    skipped = 0
    for rd in data.road_divider:
        if rd.road_segment_token is None:
            skipped += 1
            continue
        lt = str(rd.line_token)
        shape = line_geom_cache.get(lt)
        rows.append({
            "token": mapper(str(rd.token)),
            "map_set_id": map_set_id,
            "source_token": str(rd.token),
            "location": location,
            "line_token": mapper(lt),
            "road_segment_token": mapper(str(rd.road_segment_token)),
            "geom": _wkb(shape) if shape else None,
        })

    n = await _upsert_ignore(db, RoadDivider, rows)
    logger.info("[%s] road_dividers: %d inserted (skipped null road_segment: %d)", location, n, skipped)


async def _import_ped_crossings(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    polygon_schema_map: dict[str, PolygonS],
    node_map: dict[str, tuple[float, float]],
    db: AsyncSession,
) -> None:
    rows = []
    skipped = 0
    for pc in data.ped_crossing:
        if pc.road_segment_token is None:
            skipped += 1
            continue
        pt = str(pc.polygon_token)
        poly_schema = polygon_schema_map.get(pt)
        geom_wkb = _build_polygon_wkb(poly_schema, node_map, location) if poly_schema else None
        rows.append({
            "token": mapper(str(pc.token)),
            "map_set_id": map_set_id,
            "source_token": str(pc.token),
            "location": location,
            "polygon_token": mapper(pt),
            "road_segment_token": mapper(str(pc.road_segment_token)),
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, PedCrossing, rows)
    logger.info("[%s] ped_crossings: %d inserted (skipped null road_segment: %d)", location, n, skipped)


async def _import_walkways(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    polygon_schema_map: dict[str, PolygonS],
    node_map: dict[str, tuple[float, float]],
    db: AsyncSession,
) -> None:
    rows = []
    for w in data.walkway:
        pt = str(w.polygon_token)
        poly_schema = polygon_schema_map.get(pt)
        geom_wkb = _build_polygon_wkb(poly_schema, node_map, location) if poly_schema else None
        rows.append({
            "token": mapper(str(w.token)),
            "map_set_id": map_set_id,
            "source_token": str(w.token),
            "location": location,
            "polygon_token": mapper(pt),
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, Walkway, rows)
    logger.info("[%s] walkways: %d inserted", location, n)


async def _import_stop_lines(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    polygon_schema_map: dict[str, PolygonS],
    node_map: dict[str, tuple[float, float]],
    valid_road_block_tokens: set[str],
    db: AsyncSession,
) -> None:
    """StopLine を挿入。road_block_token が挿入済みセットにない場合は NULL にする（nullable=True）。"""
    rows = []
    for sl in data.stop_line:
        pt = str(sl.polygon_token)
        poly_schema = polygon_schema_map.get(pt)
        geom_wkb = _build_polygon_wkb(poly_schema, node_map, location) if poly_schema else None
        rb_token = str(sl.road_block_token) if sl.road_block_token else None
        if rb_token and rb_token not in valid_road_block_tokens:
            rb_token = None
        rows.append({
            "token": mapper(str(sl.token)),
            "map_set_id": map_set_id,
            "source_token": str(sl.token),
            "location": location,
            "polygon_token": mapper(pt),
            "stop_line_type": sl.stop_line_type,
            "road_block_token": mapper(rb_token),
            # ped_crossings / traffic_lights 行を指す参照リストなので名前空間化する
            "ped_crossing_tokens": map_token_list(mapper, sl.ped_crossing_tokens),
            "traffic_light_tokens": map_token_list(mapper, sl.traffic_light_tokens),
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, StopLine, rows)
    logger.info("[%s] stop_lines: %d inserted", location, n)


async def _import_carpark_areas(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    polygon_schema_map: dict[str, PolygonS],
    node_map: dict[str, tuple[float, float]],
    valid_road_block_tokens: set[str],
    db: AsyncSession,
) -> None:
    """CarparkArea を挿入。road_block_token が null またはスキップ済みの場合はレコードごとスキップ（nullable=False）。"""
    rows = []
    skipped = 0
    for ca in data.carpark_area:
        rb_token = str(ca.road_block_token) if ca.road_block_token else None
        if not rb_token or rb_token not in valid_road_block_tokens:
            skipped += 1
            continue
        pt = str(ca.polygon_token)
        poly_schema = polygon_schema_map.get(pt)
        geom_wkb = _build_polygon_wkb(poly_schema, node_map, location) if poly_schema else None
        rows.append({
            "token": mapper(str(ca.token)),
            "map_set_id": map_set_id,
            "source_token": str(ca.token),
            "location": location,
            "polygon_token": mapper(pt),
            "orientation": ca.orientation,
            "road_block_token": mapper(rb_token),
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, CarparkArea, rows)
    logger.info("[%s] carpark_areas: %d inserted (skipped invalid road_block: %d)", location, n, skipped)


async def _import_traffic_lights(
    data: MapExpansion,
    location: str,
    map_set_id: str,
    mapper: TokenMapper,
    valid_road_block_tokens: set[str],
    db: AsyncSession,
) -> None:
    """TrafficLight を挿入。from_road_block_token が null またはスキップ済みの場合はスキップ（nullable=False）。"""
    rows = []
    skipped = 0
    for tl in data.traffic_light:
        rb_token = str(tl.from_road_block_token) if tl.from_road_block_token else None
        if not rb_token or rb_token not in valid_road_block_tokens:
            skipped += 1
            continue
        geom_wkb = _build_point_wkb(tl.pose.tx, tl.pose.ty, location)
        rows.append({
            "token": mapper(str(tl.token)),
            "map_set_id": map_set_id,
            "source_token": str(tl.token),
            "location": location,
            "line_token": mapper(str(tl.line_token)),
            "traffic_light_type": tl.traffic_light_type,
            "from_road_block_token": mapper(rb_token),
            "items": [item.model_dump(mode="json") for item in tl.items],
            "pose": tl.pose.model_dump(mode="json"),
            "geom": geom_wkb,
        })

    n = await _upsert_ignore(db, TrafficLight, rows)
    logger.info("[%s] traffic_lights: %d inserted (skipped null road_block: %d)", location, n, skipped)


# ── エントリーポイント ─────────────────────────────────────────────────────────

async def import_map(
    location: str,
    map_set_id: str,
    map_set_root: str,
) -> None:
    """指定ロケーションの Map expansion JSON を DB に一括投入する（冪等）。

    Parameters
    ----------
    location:
        マップロケーション名。例: "boston-seaport", "singapore-onenorth"
    map_set_id:
        投入先マップセットの ID。token の名前空間にも使う。
    map_set_root:
        map_sets.dataroot と同じ **DATA_ROOT からの相対パス**（例: 'nuscenes', 'maps1'）。
        データセットルート相当の粒度で渡す（'nuscenes/maps' ではない）。
        配下に maps/expansion/{location}.json がある前提。
    """
    t0 = time.perf_counter()
    mapper = make_token_mapper(map_set_id)
    relative_path = f"maps/expansion/{location}.json"
    logger.info("[%s] Loading map: %s", location, relative_path)

    if settings.DEPLOY_ENV == "local": # ローカル環境ではファイルシステムから直接読み込む（開発用）。本番環境ではストレージから読み込む。
        with open(resolve_data_path(map_set_root, relative_path)) as f:
            raw = json.load(f)
    else: # 本番環境ではストレージから読み込む（S3 など）。ストレージアクセスは遅い可能性があるため、全データを一度に読み込んでから JSON パースする。
        data = read_file(map_set_root, relative_path)
        raw = json.load(io.BytesIO(data))

    logger.info("[%s] JSON loaded (%.1fs), validating schema...", location, time.perf_counter() - t0)

    data = MapExpansion.model_validate(raw)
    logger.info("[%s] Schema validated (%.1fs)", location, time.perf_counter() - t0)

    # ノードルックアップ: token_str → (x, y)
    node_map: dict[str, tuple[float, float]] = {
        str(n.token): (n.x, n.y) for n in data.node
    }

    # ポリゴンスキーマルックアップ: token_str → PolygonS（ジオメトリ再構築用）
    polygon_schema_map: dict[str, PolygonS] = {
        str(p.token): p for p in data.polygon if p.token is not None
    }

    async with AsyncSessionLocal() as db:
        try:
            await _import_map_meta(data, location, map_set_id, mapper, db, map_set_root)

            # map_polygons / map_lines はFK依存なし → 順次挿入（geomキャッシュ取得）
            geom_cache = await _import_map_polygons(data, location, map_set_id, mapper, node_map, db)
            line_geom_cache = await _import_map_lines(data, location, map_set_id, mapper, node_map, db)

            # FK順: drivable_areas → road_segments → road_blocks
            await _import_drivable_areas(data, location, map_set_id, mapper, geom_cache, db)
            await _import_road_segments(data, location, map_set_id, mapper, polygon_schema_map, geom_cache, node_map, db)
            valid_rb_tokens = await _import_road_blocks(data, location, map_set_id, mapper, polygon_schema_map, node_map, db)

            # road_blocks 以降（map_polygons / map_lines に依存するが road_blocks 間は独立）
            await _import_lanes(data, location, map_set_id, mapper, polygon_schema_map, node_map, db)
            await _import_lane_connectors(data, location, map_set_id, mapper, polygon_schema_map, node_map, db)
            await _import_lane_dividers(data, location, map_set_id, mapper, line_geom_cache, db)
            await _import_road_dividers(data, location, map_set_id, mapper, line_geom_cache, db)

            # 最終層（road_segments / road_blocks に依存）
            await _import_ped_crossings(data, location, map_set_id, mapper, polygon_schema_map, node_map, db)
            await _import_walkways(data, location, map_set_id, mapper, polygon_schema_map, node_map, db)
            await _import_stop_lines(data, location, map_set_id, mapper, polygon_schema_map, node_map, valid_rb_tokens, db)
            await _import_carpark_areas(data, location, map_set_id, mapper, polygon_schema_map, node_map, valid_rb_tokens, db)
            await _import_traffic_lights(data, location, map_set_id, mapper, valid_rb_tokens, db)

            await db.commit()
            logger.info("[%s] Map import complete. (total=%.1fs)", location, time.perf_counter() - t0)

        except Exception:
            await db.rollback()
            logger.exception("[%s] Map import failed", location)
            raise


async def import_all_maps(
    map_set_id: str,
    map_set_root: str,
) -> None:
    """全4ロケーションを指定 map_set に順次インポートする。

    map_set_root は DATA_ROOT からの相対パス（データセットルート相当の粒度）。
    """
    t_all = time.perf_counter()
    locations = [
        "boston-seaport",
        "singapore-onenorth",
        "singapore-hollandvillage",
        "singapore-queenstown",
    ]
    logger.info("=== Map expansion import start (%d locations, map_set=%s) ===", len(locations), map_set_id)
    for loc in locations:
        await import_map(loc, map_set_id, map_set_root)
    logger.info("=== Map expansion import complete. (total=%.1fs) ===", time.perf_counter() - t_all)
