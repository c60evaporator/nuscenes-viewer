"""nuScenes 形式エクスポートエンドポイント."""
import io
import json
import zipfile

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentDataset, get_db
from app.models.dataset import Dataset
from app.models.scene import Scene
from app.schemas.export import TokenFormat
from app.services.nuscenes_export_service import NuScenesExportService

_TOKEN_FORMAT_QUERY = Query(
    TokenFormat.SOURCE,
    description=(
        "出力する token の空間。source（既定）= 元データセットの token で "
        "devkit / 公開結果と照合できる。internal = 名前空間化後の token（DB 突き合わせ用）"
    ),
)


router = APIRouter(prefix='/export', tags=['export'])

_EXPECTED_FILES = {
    'sample_annotation.json', 'instance.json', 'category.json',
    'attribute.json', 'visibility.json', 'sample.json', 'scene.json',
    'sample_data.json', 'calibrated_sensor.json', 'ego_pose.json',
    'log.json', 'map.json', 'sensor.json',
}


@router.get('/nuscenes/{scene_token}')
async def export_nuscenes_scene(
    scene_token: str,
    dataset: CurrentDataset,
    token_format: TokenFormat = _TOKEN_FORMAT_QUERY,
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """単一シーンの nuScenes 形式メタデータを ZIP で返す.

    他データセットの scene_token は 404（存在しない場合と区別しない）。
    scene_token は常に **DB の token**（名前空間化後）で指定する。
    token_format が変えるのは出力 JSON の中身だけで、URL の解釈は変わらない。
    """
    result = await db.execute(
        select(Scene).where(
            Scene.token == scene_token,
            Scene.dataset_id == dataset.id,
        )
    )
    if result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scene '{scene_token}' not found",
        )
    return await _build_export_response(db, scene_token, dataset, token_format)


@router.get('/nuscenes')
async def export_nuscenes_all(
    dataset: CurrentDataset,
    token_format: TokenFormat = _TOKEN_FORMAT_QUERY,
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """指定データセットの全シーンの nuScenes 形式メタデータを ZIP で返す."""
    return await _build_export_response(db, None, dataset, token_format)


async def _build_export_response(
    db: AsyncSession,
    scene_token: str | None,
    dataset: Dataset,
    token_format: TokenFormat,
) -> StreamingResponse:
    service  = NuScenesExportService(db, dataset)
    records  = await service.build_all_records(scene_token, token_format)
    warnings = service.validate_consistency(records)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for filename, data in records.items():
            zf.writestr(filename, json.dumps(data, indent=2, ensure_ascii=False))
        if warnings:
            zf.writestr('WARNINGS.txt', '\n'.join(warnings) + '\n')
    buf.seek(0)

    # internal は取り違えると再インポートで uuid5 が二重に掛かるため、名前で区別できるようにする
    suffix = '' if token_format is TokenFormat.SOURCE else f'_{token_format.value}'
    download_filename = (
        f'nuscenes_export_{scene_token}{suffix}.zip' if scene_token
        else f'nuscenes_export_all{suffix}.zip'
    )

    return StreamingResponse(
        buf,
        media_type='application/zip',
        headers={
            'Content-Disposition':           f'attachment; filename="{download_filename}"',
            'X-Export-Warning-Count':        str(len(warnings)),
            'Access-Control-Expose-Headers': 'X-Export-Warning-Count, Content-Disposition',
        },
    )
