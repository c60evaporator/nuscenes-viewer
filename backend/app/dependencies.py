from typing import Annotated, AsyncGenerator

from fastapi import Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.dataset import Dataset
from app.repositories.dataset import DatasetRepository


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


DBSession = Annotated[AsyncSession, Depends(get_db)]


async def get_dataset(
    dataset_id: str = Query(..., description="対象データセットID"),
    db: AsyncSession = Depends(get_db),
) -> Dataset:
    """クエリの dataset_id から Dataset を解決する（無ければ 404）.

    現状は maps 系エンドポイントのみが使用する。読み取り経路の dataset スコープ化
    （Step 2）で他エンドポイントにも横展開する前提の共通依存。
    """
    ds = await DatasetRepository(db).get_by_id(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f"Dataset not found: {dataset_id}")
    return ds


CurrentDataset = Annotated[Dataset, Depends(get_dataset)]
