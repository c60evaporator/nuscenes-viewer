"""nuScenes 形式 JSON エクスポートサービス.

マージ済みアノテーションを含む 13 ファイル分のレコードを組み立て,
整合性チェック結果を警告メッセージとして返す.
"""
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.schemas.export import TokenFormat
from app.services.export_token_map import (
    build_source_token_map,
    collect_tokens,
    translate_records,
)
from app.services.nuscenes_export_builders import (
    build_attribute_records,
    build_calibrated_sensor_records,
    build_category_records,
    build_ego_pose_records,
    build_instance_records,
    build_log_records,
    build_map_records,
    build_sample_annotation_records,
    build_sample_data_records,
    build_sample_records,
    build_scene_records,
    build_sensor_records,
    build_visibility_records,
)


class NuScenesExportService:
    """nuScenes 形式エクスポートサービス.

    出力は常に 1 つの dataset に閉じる（複数データセットを混ぜた ZIP は
    devkit で読めない nuScenes JSON になるため）。
    scene_token が None の場合はその dataset の全シーン分を出力する.
    """

    def __init__(self, db: AsyncSession, dataset: Dataset) -> None:
        self.db      = db
        self.dataset = dataset

    async def build_all_records(
        self,
        scene_token: str | None,
        token_format: TokenFormat = TokenFormat.SOURCE,
    ) -> dict[str, list[dict]]:
        """全 13 ファイルの内容を組み立てて辞書で返す.

        token_format=SOURCE のときは、組み立て後に全 token を source 空間へ
        一括変換する（builder 側には手を入れない）。source_token を持たない
        ユーザー追加レコードは名前空間化後の token のまま出力される。
        """
        ds_id      = self.dataset.id
        map_set_id = self.dataset.map_set_id   # マップ系だけ map_set スコープ
        records = {
            'sample_annotation.json': await build_sample_annotation_records(self.db, scene_token, ds_id),
            'instance.json':          await build_instance_records(self.db, scene_token, ds_id),
            'category.json':          await build_category_records(self.db, ds_id),
            'attribute.json':         await build_attribute_records(self.db, ds_id),
            'visibility.json':        await build_visibility_records(self.db, ds_id),
            'sample.json':            await build_sample_records(self.db, scene_token, ds_id),
            'scene.json':             await build_scene_records(self.db, scene_token, ds_id),
            'sample_data.json':       await build_sample_data_records(self.db, scene_token, ds_id),
            'calibrated_sensor.json': await build_calibrated_sensor_records(self.db, scene_token, ds_id),
            'ego_pose.json':          await build_ego_pose_records(self.db, scene_token, ds_id),
            'log.json':               await build_log_records(self.db, scene_token, ds_id),
            'map.json':               await build_map_records(self.db, scene_token, ds_id, map_set_id),
            'sensor.json':            await build_sensor_records(self.db, ds_id),
        }
        if token_format is TokenFormat.INTERNAL:
            return records

        token_map = await build_source_token_map(
            self.db, ds_id, map_set_id, collect_tokens(records)
        )
        return translate_records(records, token_map)

    def validate_consistency(
        self, records: dict[str, list[dict]]
    ) -> list[str]:
        """整合性チェック. 警告メッセージのリストを返す.

        build_all_records の戻り値（= token 変換後）に対して実行すること。
        警告文が実際に出力された token を引用しないと、ユーザーが JSON 内で
        該当レコードを探せないため。

        チェック項目:
          1. prev/next の参照先が出力対象に存在するか
          2. 双方向 chain の整合性 (A.next=B なら B.prev=A)
          3. annotation の instance_token の参照先が存在するか
          (孤立 instance は build_instance_records で既に除外済み)
        """
        annotations = records['sample_annotation.json']
        instances   = records['instance.json']

        warnings: list[str] = []
        ann_tokens      = {a['token'] for a in annotations}
        instance_tokens = {i['token'] for i in instances}
        ann_by_token    = {a['token']: a for a in annotations}

        for ann in annotations:
            prev_tok = ann['prev']
            next_tok = ann['next']

            if prev_tok and prev_tok not in ann_tokens:
                warnings.append(
                    f"Annotation {ann['token']}: prev='{prev_tok}' refers to non-existent annotation"
                )
            if next_tok and next_tok not in ann_tokens:
                warnings.append(
                    f"Annotation {ann['token']}: next='{next_tok}' refers to non-existent annotation"
                )
            if next_tok and next_tok in ann_by_token:
                next_ann = ann_by_token[next_tok]
                if next_ann['prev'] != ann['token']:
                    warnings.append(
                        f"Chain inconsistency: {ann['token']}.next='{next_tok}' "
                        f"but {next_tok}.prev='{next_ann['prev']}'"
                    )
            if ann['instance_token'] not in instance_tokens:
                warnings.append(
                    f"Annotation {ann['token']}: instance_token='{ann['instance_token']}' not in export"
                )

        return warnings
