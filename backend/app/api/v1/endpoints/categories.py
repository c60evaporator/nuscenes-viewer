from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentDataset, get_db
from app.repositories.annotation import AnnotationRepository
from app.schemas.annotation import CategoryResponse

router = APIRouter(tags=["categories"])


@router.get("/categories", response_model=list[CategoryResponse])
async def list_categories(
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    """カテゴリ一覧。categories は dataset ごとに token が分かれるため dataset で絞る。"""
    cats = await AnnotationRepository(db).get_all_categories(dataset.id)
    return [CategoryResponse.model_validate(c) for c in cats]
