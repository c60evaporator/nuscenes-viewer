from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.converters.dataset import DatasetConverter
from app.dependencies import get_db
from app.repositories.dataset import DatasetRepository, MapSetRepository
from app.schemas.common import PaginatedResponse
from app.schemas.dataset import DatasetResponse, DatasetStatsResponse, MapSetResponse
from app.services.dataset_stats_service import build_dataset_stats

router = APIRouter(tags=["datasets"])


@router.get("/datasets", response_model=PaginatedResponse[DatasetResponse])
async def list_datasets(
    limit:  int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """データセット一覧。map_set 未紐付けの行は map_set_id / map_set_name が null になる。"""
    total, rows = await DatasetRepository(db).get_all(limit, offset)
    return PaginatedResponse(
        total=total, limit=limit, offset=offset,
        items=[DatasetConverter.to_response(ds, name) for ds, name in rows],
    )


@router.get("/datasets/{dataset_id}", response_model=DatasetResponse)
async def get_dataset_by_id(dataset_id: str, db: AsyncSession = Depends(get_db)):
    repo = DatasetRepository(db)
    dataset = await repo.get_by_id(dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail=f"Dataset not found: {dataset_id}")
    return DatasetConverter.to_response(dataset, await repo.get_map_set_name(dataset))


@router.get("/datasets/{dataset_id}/stats", response_model=DatasetStatsResponse)
async def get_dataset_stats(dataset_id: str, db: AsyncSession = Depends(get_db)):
    """データセットの統計情報（Change Dataset モーダルの詳細ペイン用）.

    「まだ選択していないデータセット」の中身を見るためのものなので、
    URL に {dataset_id} を含むが **dataset スコープ外**（router.py の
    DATASET_SCOPED_PREFIX は付けない）。
    """
    dataset = await DatasetRepository(db).get_by_id(dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail=f"Dataset not found: {dataset_id}")
    return await build_dataset_stats(db, dataset)


@router.get("/map-sets", response_model=PaginatedResponse[MapSetResponse])
async def list_map_sets(
    limit:  int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """マップ一式（map_set）の一覧。dataset への紐付けは scripts/link_map_set.py で行う。"""
    total, map_sets = await MapSetRepository(db).get_all(limit, offset)
    return PaginatedResponse(
        total=total, limit=limit, offset=offset,
        items=[DatasetConverter.to_map_set_response(m) for m in map_sets],
    )
