from typing import Annotated, AsyncGenerator

from fastapi import Depends, HTTPException, Path
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.dataset import Dataset
from app.repositories.dataset import DatasetRepository


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


DBSession = Annotated[AsyncSession, Depends(get_db)]


async def get_dataset(
    dataset_id: str = Path(..., description="対象データセットID"),
    db: AsyncSession = Depends(get_db),
) -> Dataset:
    """パスの /datasets/{dataset_id} から Dataset を解決する（無ければ 404）.

    この依存（= CurrentDataset）を使うエンドポイントのルーターは、必ず
    app/api/v1/router.py で DATASET_SCOPED_PREFIX を付けて登録すること。
    FastAPI は「Path 宣言なのにルートにその変数が無い」を起動時に検査しないため、
    prefix の付け忘れは起動時エラーではなく **リクエスト時の 422** として現れる。
    tests/integration/test_api_route_scope.py がルート一覧を突き合わせて検出する。
    """
    ds = await DatasetRepository(db).get_by_id(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f"Dataset not found: {dataset_id}")
    return ds


CurrentDataset = Annotated[Dataset, Depends(get_dataset)]
