import io

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.converters.sensor import SensorConverter
from app.core.config import settings
from app.dependencies import CurrentDataset, get_db
from app.repositories.sensor import SensorRepository
from app.schemas.common import PaginatedResponse
from app.schemas.sensor import (
    CalibratedSensorResponse,
    EgoPoseResponse,
    SensorResponse,
)
from app.lib.storage import get_cloudfront_url, read_file

_IMAGE_FORMATS = {"jpg", "jpeg", "png"}

router = APIRouter(tags=["sensors"])


# ── Sensor ────────────────────────────────────────────────────────────────────

@router.get("/sensors", response_model=PaginatedResponse[SensorResponse])
async def list_sensors(
    dataset: CurrentDataset,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    total, sensors = await SensorRepository(db).get_all_sensors(dataset.id, limit, offset)
    return PaginatedResponse(
        total=total, limit=limit, offset=offset,
        items=[SensorConverter.to_sensor_response(s) for s in sensors],
    )


@router.get("/sensors/{token}", response_model=SensorResponse)
async def get_sensor(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    sensor = await SensorRepository(db).get_sensor_by_token(token, dataset.id)
    if not sensor:
        raise HTTPException(status_code=404, detail="Sensor not found")
    return SensorConverter.to_sensor_response(sensor)


# ── CalibratedSensor ──────────────────────────────────────────────────────────

@router.get(
    "/calibrated-sensors",
    response_model=PaginatedResponse[CalibratedSensorResponse],
)
async def list_calibrated_sensors(
    dataset: CurrentDataset,
    limit: int = Query(50, ge=1, le=99999),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    total, css = await SensorRepository(db).get_all_calibrated_sensors(
        dataset.id, limit, offset
    )
    return PaginatedResponse(
        total=total, limit=limit, offset=offset,
        items=[SensorConverter.to_calibrated_sensor_response(cs) for cs in css],
    )


@router.get("/calibrated-sensors/{token}", response_model=CalibratedSensorResponse)
async def get_calibrated_sensor(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    cs = await SensorRepository(db).get_calibrated_sensor_by_token(token, dataset.id)
    if not cs:
        raise HTTPException(status_code=404, detail="CalibratedSensor not found")
    return SensorConverter.to_calibrated_sensor_response(cs)


# ── EgoPose ───────────────────────────────────────────────────────────────────

@router.get("/ego-poses", response_model=PaginatedResponse[EgoPoseResponse])
async def list_ego_poses(
    dataset: CurrentDataset,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    total, poses = await SensorRepository(db).get_all_ego_poses(dataset.id, limit, offset)
    return PaginatedResponse(
        total=total, limit=limit, offset=offset,
        items=[SensorConverter.to_ego_pose_response(p) for p in poses],
    )


@router.get("/ego-poses/{token}", response_model=EgoPoseResponse)
async def get_ego_pose(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    pose = await SensorRepository(db).get_ego_pose_by_token(token, dataset.id)
    if not pose:
        raise HTTPException(status_code=404, detail="EgoPose not found")
    return SensorConverter.to_ego_pose_response(pose)


# ── SampleData ego-pose ───────────────────────────────────────────────────────

@router.get("/sensor-data/{token}/ego-pose", response_model=EgoPoseResponse)
async def get_sensor_data_ego_pose(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    pose = await SensorRepository(db).get_ego_pose_by_sample_data_token(token, dataset.id)
    if not pose:
        raise HTTPException(status_code=404, detail="EgoPose not found")
    return SensorConverter.to_ego_pose_response(pose)


# ── SampleData image ──────────────────────────────────────────────────────────

def _downscale_image(data: bytes, fileformat: str, max_size: int) -> bytes:
    """画像の長辺が max_size 以下になるよう縮小する。元サイズ以下なら再エンコードせず元 bytes を返す。"""
    from PIL import Image

    img = Image.open(io.BytesIO(data))
    if max(img.size) <= max_size:
        return data
    img.thumbnail((max_size, max_size), Image.LANCZOS)
    buf = io.BytesIO()
    if fileformat.lower() == "png":
        img.save(buf, format="PNG", optimize=True)
    else:
        img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


@router.get("/sensor-data/{token}/image")
async def get_sensor_data_image(
    token: str,
    dataset: CurrentDataset,
    max_size: int | None = Query(None, ge=64, le=4096, description="画像の長辺の最大px（縮小して転送量を削減）"),
    db: AsyncSession = Depends(get_db),
):
    """センサー画像バイナリを配信する。

    max_size はローカル配信時のみ有効（aws 環境では CloudFront URL の原本配信となり無視される）。
    """
    sd = await SensorRepository(db).get_sample_data_by_token(token, dataset.id)
    if not sd:
        raise HTTPException(status_code=404, detail="SampleData not found")
    if sd.fileformat.lower() not in _IMAGE_FORMATS:
        raise HTTPException(status_code=400, detail=f"Not an image: {sd.fileformat}")

    if settings.DEPLOY_ENV == "aws":
        return JSONResponse({"url": get_cloudfront_url(dataset.dataroot, sd.filename)})

    try:
        data = read_file(dataset.dataroot, sd.filename)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Image file not found")

    if max_size is not None:
        data = _downscale_image(data, sd.fileformat, max_size)

    media_type = "image/png" if sd.fileformat.lower() == "png" else "image/jpeg"
    return StreamingResponse(
        io.BytesIO(data),
        media_type=media_type,
        headers={"Content-Length": str(len(data)), "Cache-Control": "public, max-age=86400"},
    )


# ── SampleData pointcloud ─────────────────────────────────────────────────────

@router.get("/sensor-data/{token}/pointcloud")
async def get_sensor_data_pointcloud(
    token: str,
    dataset: CurrentDataset,
    ref_sensor_token: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    sd = await SensorRepository(db).get_sample_data_by_token(token, dataset.id)
    if not sd:
        raise HTTPException(status_code=404, detail="SampleData not found")

    # ── LiDAR（.pcd.bin）──────────────────────────────────────────
    if sd.filename.endswith(".pcd.bin"):
        try:
            data = read_file(dataset.dataroot, sd.filename)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Pointcloud file not found")
        pts = np.frombuffer(data, dtype=np.float32).reshape(-1, 5)
        points = pts[:, :4].tolist()
        return {"points": points, "num_points": len(points)}

    # ── RADAR（.pcd）──────────────────────────────────────────────
    if sd.filename.endswith(".pcd") and sd.fileformat.lower() == "pcd":
        try:
            data = read_file(dataset.dataroot, sd.filename)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Pointcloud file not found")
        points = _parse_pcd_bytes(data)  # ← bytes版に変更
        if ref_sensor_token and points:
            points = await _transform_to_ref_sensor(
                points, sd.calibrated_sensor_token, ref_sensor_token, dataset.id, db,
            )
        return {"points": points, "num_points": len(points)}

    raise HTTPException(
        status_code=400,
        detail=f"Unsupported pointcloud format: {sd.fileformat}, {sd.filename}",
    )


def _quat_to_rot(q: list[float]) -> np.ndarray:
    w, x, y, z = q
    return np.array([
        [1 - 2*(y*y + z*z),  2*(x*y - z*w),    2*(x*z + y*w)],
        [2*(x*y + z*w),      1 - 2*(x*x + z*z), 2*(y*z - x*w)],
        [2*(x*z - y*w),      2*(y*z + x*w),    1 - 2*(x*x + y*y)],
    ])


async def _transform_to_ref_sensor(
    points:           list[list[float]],
    src_sensor_token: str,
    ref_sensor_token: str,
    dataset_id:       str,
    db:               AsyncSession,
) -> list[list[float]]:
    """点群を src センサー座標系から ref センサー座標系に変換する（RADAR → LIDAR_TOP）"""
    repo   = SensorRepository(db)
    src_cs = await repo.get_calibrated_sensor_by_token(src_sensor_token, dataset_id)
    ref_cs = await repo.get_calibrated_sensor_by_token(ref_sensor_token, dataset_id)
    if not src_cs or not ref_cs:
        return points

    R_src     = _quat_to_rot(src_cs.rotation)
    src_trans = np.array(src_cs.translation)
    R_ref     = _quat_to_rot(ref_cs.rotation)
    ref_trans = np.array(ref_cs.translation)

    pts = np.array([p[:3] for p in points], dtype=np.float64)   # (N, 3)
    pts = (R_src @ pts.T).T + src_trans                          # src → Ego
    pts = (R_ref.T @ (pts - ref_trans).T).T                      # Ego → ref

    return [
        [float(pts[i, 0]), float(pts[i, 1]), float(pts[i, 2]),
         float(points[i][3]) if len(points[i]) > 3 else 0.0]
        for i in range(len(points))
    ]


def _parse_pcd_bytes(content: bytes) -> list[list[float]]:
    """標準PCD形式（binary/ascii）をbytesからパースしてx,y,z,intensityのリストを返す"""
    # ヘッダーを行単位で読み、DATA行の直後からデータ開始
    header_lines = []
    pos = 0
    data_type = ""
    while pos < len(content):
        end = content.find(b"\n", pos)
        if end == -1:
            break
        line = content[pos:end].decode("utf-8", errors="ignore").strip()
        header_lines.append(line)
        pos = end + 1
        if line.startswith("DATA"):
            data_type = line.split()[1]
            break

    # 以降は元の_parse_pcdと同じ処理
    data_start = pos
    fields: list[str] = []
    size:   list[int] = []
    types:  list[str] = []
    count:  list[int] = []
    num_points = 0

    for line in header_lines:
        if line.startswith("FIELDS"):
            fields = line.split()[1:]
        elif line.startswith("SIZE"):
            size = [int(s) for s in line.split()[1:]]
        elif line.startswith("TYPE"):
            types = line.split()[1:]
        elif line.startswith("COUNT"):
            count = [int(c) for c in line.split()[1:]]
        elif line.startswith("POINTS"):
            num_points = int(line.split()[1])

    if not fields or not size or not types or not count:
        return []

    def get_dtype(s: int, t: str):
        if t == "F":
            return {4: np.float32, 8: np.float64}.get(s, np.float32)
        elif t == "I":
            return {1: np.int8, 2: np.int16, 4: np.int32, 8: np.int64}.get(s, np.int32)
        else: # U (unsigned int) or others
            return {1: np.uint8, 2: np.uint16, 4: np.uint32, 8: np.uint64}.get(s, np.uint32)

    dtypes = [get_dtype(s, t) for s, t in zip(size, types)]

    if data_type == "ascii":
        lines = content[data_start:].decode("utf-8", errors="ignore").strip().splitlines()
        points = []
        for line in lines[:num_points]:
            vals = [float(v) for v in line.split()]
            if len(vals) >= 3:
                intensity = vals[3] if len(vals) > 3 else 0.0
                points.append([vals[0], vals[1], vals[2], intensity])
        return points

    if data_type == "binary":
        point_step = sum(s * c for s, c in zip(size, count))
        data = content[data_start:]
        points = []
        for i in range(num_points):
            base = i * point_step
            if base + point_step > len(data):
                break
            vals: list[float] = []
            field_offset = 0
            for s, c, dtype in zip(size, count, dtypes):
                for _ in range(c):
                    chunk = data[base + field_offset: base + field_offset + s]
                    vals.append(float(np.frombuffer(chunk, dtype=dtype)[0]))
                    field_offset += s
            if len(vals) >= 3:
                intensity = vals[3] if len(vals) > 3 else 0.0
                points.append([vals[0], vals[1], vals[2], intensity])
        return points

    return []
