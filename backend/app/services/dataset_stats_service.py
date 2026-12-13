"""データセット統計（GET /datasets/{dataset_id}/stats）のサービス層.

件数の定義は **対応する一覧エンドポイントの `total` と一致させる**。
モーダルに出る数字と一覧画面の件数が食い違うと、どちらが正しいのか分からなくなるため。

  annotation_count : AnnotationRepository.get_all と同じ式
                     （sample_annotations − delete された base − add された edit）
  instance_count   : AnnotationRepository.get_all_instances と同じ
                     （instances + instance_edits。edit は「仮想 instance」として一覧に出る）
  scene / sample / log : 各テーブルの単純カウント
"""
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.annotation import Instance, SampleAnnotation
from app.models.annotation_edit import InstanceEdit
from app.models.dataset import Dataset
from app.models.scene import Log, Sample, Scene
from app.repositories.dataset import DatasetRepository
from app.schemas.dataset import DatasetStatsResponse


async def build_dataset_stats(db: AsyncSession, dataset: Dataset) -> DatasetStatsResponse:
    repo = DatasetRepository(db)
    ds_id = dataset.id

    scene_count    = await repo.count_rows(Scene, ds_id)
    sample_count   = await repo.count_rows(Sample, ds_id)
    log_count      = await repo.count_rows(Log, ds_id)

    # 一覧では instance_edits も「仮想 instance」として 1 件に数えられる
    instance_count = (
        await repo.count_rows(Instance, ds_id)
        + await repo.count_rows(InstanceEdit, ds_id)
    )

    # 元 − 削除 + 追加。delete は base_token の異なり数で数える（同一 base の重複削除対策）
    base_count  = await repo.count_rows(SampleAnnotation, ds_id)
    edit_counts = await repo.get_annotation_edit_counts(ds_id)
    deleted_bases = edit_counts.get("delete", (0, 0))[1]
    added         = edit_counts.get("add", (0, 0))[0]
    annotation_count = base_count - deleted_bases + added

    return DatasetStatsResponse(
        scene_count=scene_count,
        sample_count=sample_count,
        instance_count=instance_count,
        annotation_count=annotation_count,
        log_count=log_count,
        locations=sorted(await repo.get_log_locations(ds_id)),
        map_set_name=await repo.get_map_set_name(dataset),
        sensor_channels=await repo.get_sensor_channels(ds_id),
    )
