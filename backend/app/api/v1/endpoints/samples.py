from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.converters.annotation import AnnotationConverter
from app.converters.scene import SceneConverter
from app.dependencies import CurrentDataset, get_db
from app.repositories.annotation import AnnotationRepository
from app.repositories.scene import SceneRepository
from app.repositories.sensor import SensorRepository
from app.services.annotation_merger import compute_instance_stats
from app.schemas.annotation import AnnotationResponse, SampleInstanceResponse
from app.schemas.scene import SampleResponse
from app.schemas.sensor import SensorDataBriefResponse

router = APIRouter(prefix="/samples", tags=["samples"])


async def _require_sample(db: AsyncSession, token: str, dataset_id: str) -> None:
    """sample が当該データセットに存在することを確認する（無ければ 404）."""
    if await SceneRepository(db).get_sample_by_token(token, dataset_id) is None:
        raise HTTPException(status_code=404, detail="Sample not found")


@router.get("/{token}", response_model=SampleResponse)
async def get_sample(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    sample = await SceneRepository(db).get_sample_by_token(token, dataset.id)
    if sample is None:
        raise HTTPException(status_code=404, detail="Sample not found")
    return SceneConverter.to_sample_response(sample)


@router.get("/{token}/annotations", response_model=list[AnnotationResponse])
async def get_sample_annotations(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    await _require_sample(db, token, dataset.id)

    annotations = await AnnotationRepository(db).get_by_sample(token, dataset.id)
    return [AnnotationConverter.to_response(a) for a in annotations]


@router.get("/{token}/sensor-data", response_model=dict[str, SensorDataBriefResponse])
async def get_sample_sensor_data(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    await _require_sample(db, token, dataset.id)

    sample_data_list = await SensorRepository(db).get_sample_data_by_sample(
        token, dataset.id
    )
    return {
        sd.calibrated_sensor.sensor.channel: SensorDataBriefResponse.model_validate(sd)
        for sd in sample_data_list
        if sd.is_key_frame
    }


@router.get("/{token}/instances", response_model=list[SampleInstanceResponse])
async def get_sample_instances(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    await _require_sample(db, token, dataset.id)

    annotations = await AnnotationRepository(db).get_by_sample(token, dataset.id)
    seen: set[str] = set()
    instances = []
    for ann in annotations:
        if ann.instance_token not in seen:
            seen.add(ann.instance_token)
            nbr, _, _ = await compute_instance_stats(db, ann.instance_token)
            instances.append(SampleInstanceResponse(
                instance_token=ann.instance_token,
                category_name=ann.instance.category.name,
                nbr_annotations=nbr,
            ))
    return instances
