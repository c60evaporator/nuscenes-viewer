"""scene 追加（POST /scenes/import）のサービス層.

6 つの nuScenes 形式 JSON（scene / sample / sample_data / ego_pose / log /
calibrated_sensor）を 1 リクエスト・1 トランザクションで DB に投入する。

- パースは app/json_conversion/schemas_nuscenes.py の Pydantic スキーマを再利用
- 投入は app/json_conversion/to_nusc_db.py のヘルパー（_upsert_ignore / _bulk_update / _row）を再利用
  （samples / sample_data の prev/next 自己参照 FK は「None で挿入 → bulk UPDATE 補完」の
   初期インポートと同じパターン）
- コミットは末尾の 1 回のみ。途中の例外では何もコミットされない（全ロールバック）

token の名前空間化:
    アップロード JSON の token は「元データセットの token（source 空間）」である前提とし、
    バルクインポートと同じ uuid5(dataset_id, 元token) で一律変換して DB に入れる。
    calibrated_sensor.sensor_token のように DB の既存行（sensors）を指す参照も、
    その sensors 自体が同じ規則で作られているため一律変換で解決する。
    バリデーションとエラーメッセージは source 空間のまま扱い、DB と突き合わせる箇所だけ
    変換後の値を使う。

マップ未紐付け（dataset.map_set_id is None）の場合:
    照合先の map_meta が存在しないため log.location の検証をスキップし、その旨を
    SceneImportResult.warnings で返す。スキップの判断は必ずこのサービス層が
    DB の dataset.map_set_id を見て行う（リクエスト側のフラグは受け付けない）。
"""
import logging

from fastapi import HTTPException
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.json_conversion.schemas_nuscenes import (
    CalibratedSensor as CalibratedSensorSchema,
    EgoPose as EgoPoseSchema,
    Log as LogSchema,
    Sample as SampleSchema,
    SampleData as SampleDataSchema,
    Scene as SceneSchema,
)
from app.json_conversion.to_nusc_db import _bulk_update, _row, _upsert_ignore
from app.json_conversion.tokens import make_token_mapper
from app.models.scene import Log, Sample, Scene
from app.models.sensor import CalibratedSensor, EgoPose, SampleData
from app.repositories.dataset import DatasetRepository
from app.repositories.scene_import import SceneImportRepository
from app.schemas.scene_import import ImportErrorItem, SceneImportResult

logger = logging.getLogger(__name__)

# 1 ルールあたりのエラー報告上限（レスポンス肥大防止）
_ERROR_CAP = 10

_ADAPTERS = {
    "scene.json":             TypeAdapter(list[SceneSchema]),
    "sample.json":            TypeAdapter(list[SampleSchema]),
    "sample_data.json":       TypeAdapter(list[SampleDataSchema]),
    "ego_pose.json":          TypeAdapter(list[EgoPoseSchema]),
    "log.json":               TypeAdapter(list[LogSchema]),
    "calibrated_sensor.json": TypeAdapter(list[CalibratedSensorSchema]),
}


class _ErrorCollector:
    """ルールごとに上限付きでエラーを収集する."""

    def __init__(self) -> None:
        self.items: list[ImportErrorItem] = []
        self._counts: dict[str, int] = {}

    def add(self, rule: str, *, file: str | None, token: str | None, message: str) -> None:
        n = self._counts.get(rule, 0)
        self._counts[rule] = n + 1
        if n < _ERROR_CAP:
            self.items.append(ImportErrorItem(file=file, token=token, message=message))
        elif n == _ERROR_CAP:
            self.items.append(ImportErrorItem(
                file=file, token=None,
                message=f"（同種のエラーが多数あるため以降は省略: {rule}）",
            ))

    @property
    def has_errors(self) -> bool:
        return len(self.items) > 0


def _raise_422(errors: _ErrorCollector) -> None:
    raise HTTPException(
        status_code=422,
        detail=[e.model_dump() for e in errors.items],
    )


async def import_scenes_from_json(
    db: AsyncSession,
    *,
    dataset_id: str,
    scenes_json: bytes,
    samples_json: bytes,
    sample_data_json: bytes,
    ego_pose_json: bytes,
    log_json: bytes,
    calibrated_sensor_json: bytes,
    dry_run: bool = False,
) -> SceneImportResult:
    errors = _ErrorCollector()
    warnings: list[str] = []

    # ── 0. 投入先データセットの確認 ──────────────────────────────────────────
    dataset = await DatasetRepository(db).get_by_id(dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail=f"Dataset not found: {dataset_id}")
    # token 名前空間化（source 空間 → DB 空間）
    map_token = make_token_mapper(dataset_id)

    # ── 1. パース ────────────────────────────────────────────────────────────
    raw = {
        "scene.json":             scenes_json,
        "sample.json":            samples_json,
        "sample_data.json":       sample_data_json,
        "ego_pose.json":          ego_pose_json,
        "log.json":               log_json,
        "calibrated_sensor.json": calibrated_sensor_json,
    }
    parsed: dict[str, list] = {}
    for name, data in raw.items():
        try:
            parsed[name] = _ADAPTERS[name].validate_json(data)
        except ValidationError as e:
            first = e.errors()[0]
            loc = ".".join(str(x) for x in first.get("loc", ()))
            errors.add(
                "parse", file=name, token=None,
                message=f"パース失敗（{e.error_count()}件。例: {first.get('msg')} @ {loc}）",
            )
    if errors.has_errors:
        _raise_422(errors)

    scenes:  list[SceneSchema]            = parsed["scene.json"]
    samples: list[SampleSchema]           = parsed["sample.json"]
    sds:     list[SampleDataSchema]       = parsed["sample_data.json"]
    eps:     list[EgoPoseSchema]          = parsed["ego_pose.json"]
    logs:    list[LogSchema]              = parsed["log.json"]
    css:     list[CalibratedSensorSchema] = parsed["calibrated_sensor.json"]

    # ── 2. バリデーション ────────────────────────────────────────────────────
    # バッチ内の突き合わせは source 空間、DB との突き合わせは変換後の値で行う
    repo = SceneImportRepository(db)

    # map_set 未紐付けのデータセットには照合先の map_meta が無いため location 検証を省く。
    # スキップの可否は DB 上の dataset.map_set_id のみで決める（リクエスト側の申告は受け付けない）
    check_locations = dataset.map_set_id is not None
    valid_locations = (
        await repo.get_map_locations(dataset.map_set_id) if check_locations else set()
    )
    if not check_locations:
        warnings.append("マップ未紐付けのため location 検証をスキップしました")

    valid_sensor_toks = await repo.get_sensor_tokens(dataset_id)
    existing_log_toks = await repo.get_existing_tokens(
        Log, [map_token(log.token) for log in logs], dataset_id
    )
    existing_cs_toks  = await repo.get_existing_tokens(
        CalibratedSensor, [map_token(c.token) for c in css], dataset_id
    )

    scene_toks  = {s.token for s in scenes}
    sample_toks = {s.token for s in samples}
    sd_toks     = {s.token for s in sds}
    ep_toks     = {e.token for e in eps}
    log_toks    = {log.token for log in logs}
    cs_toks     = {c.token for c in css}

    # 2-a. log.location ∈ map_meta（マップ未紐付け時はスキップ）
    if check_locations:
        for log in logs:
            if log.location not in valid_locations:
                errors.add("log_location", file="log.json", token=log.token,
                           message=f"未知の location: {log.location}")

    # 2-b. calibrated_sensor.sensor_token ∈ sensors テーブル（同一データセット）
    for c in css:
        if map_token(c.sensor_token) not in valid_sensor_toks:
            errors.add("cs_sensor", file="calibrated_sensor.json", token=c.token,
                       message=f"未知の sensor_token: {c.sensor_token}")

    # 2-c. scene.log_token ∈ アップロード log ∪ DB logs（FK違反防止）
    for s in scenes:
        if s.log_token not in log_toks and map_token(s.log_token) not in existing_log_toks:
            errors.add("scene_log", file="scene.json", token=s.token,
                       message=f"log_token が log.json / DB に存在しません: {s.log_token}")

    # 2-d. sample.scene_token ∈ アップロード scene.json
    for s in samples:
        if s.scene_token not in scene_toks:
            errors.add("sample_scene", file="sample.json", token=s.token,
                       message=f"scene_token が scene.json に存在しません: {s.scene_token}")
        # prev/next はバッチ内の sample を指すこと（FK違反防止）
        for ref in (s.prev, s.next):
            if ref and ref not in sample_toks:
                errors.add("sample_chain", file="sample.json", token=s.token,
                           message=f"prev/next がバッチ内に存在しません: {ref}")

    # 2-e. sample_data の相互参照
    for sd in sds:
        if sd.sample_token not in sample_toks:
            errors.add("sd_sample", file="sample_data.json", token=sd.token,
                       message=f"sample_token が sample.json に存在しません: {sd.sample_token}")
        if sd.ego_pose_token not in ep_toks:
            errors.add("sd_ego", file="sample_data.json", token=sd.token,
                       message=f"ego_pose_token が ego_pose.json に存在しません: {sd.ego_pose_token}")
        # calibrated_sensor は dedup 対象のため DB 既存も許容
        if sd.calibrated_sensor_token not in cs_toks and map_token(sd.calibrated_sensor_token) not in existing_cs_toks:
            errors.add("sd_cs", file="sample_data.json", token=sd.token,
                       message=f"calibrated_sensor_token が calibrated_sensor.json / DB に存在しません: {sd.calibrated_sensor_token}")
        for ref in (sd.prev, sd.next):
            if ref and ref not in sd_toks:
                errors.add("sd_chain", file="sample_data.json", token=sd.token,
                           message=f"prev/next がバッチ内に存在しません: {ref}")

    # 2-f. 重複検出: scene / sample / sample_data / ego_pose は既存 DB と衝突したらエラー
    #      （calibrated_sensor / log は dedup してスキップするため対象外）
    for model, toks, fname in (
        (Scene,      scene_toks,  "scene.json"),
        (Sample,     sample_toks, "sample.json"),
        (SampleData, sd_toks,     "sample_data.json"),
        (EgoPose,    ep_toks,     "ego_pose.json"),
    ):
        # 変換後の token で DB を引き、報告は元 token（source 空間）で行う
        source_by_mapped = {map_token(t): t for t in toks}
        dup = await repo.get_existing_tokens(model, list(source_by_mapped), dataset_id)
        for t in sorted(dup):
            errors.add("duplicate", file=fname, token=source_by_mapped[t],
                       message="token が DB に既に存在します（インポート済み？）")

    if errors.has_errors:
        _raise_422(errors)

    # ── 3./4. 投入 & 集計 ────────────────────────────────────────────────────
    new_log_count = len([log for log in logs if map_token(log.token) not in existing_log_toks])
    new_cs_count  = len([c for c in css if map_token(c.token) not in existing_cs_toks])

    counts = {
        "scenes":            len(scenes),
        "samples":           len(samples),
        "sample_data":       len(sds),
        "ego_pose":          len(eps),
        "log":               new_log_count,
        "calibrated_sensor": new_cs_count,
    }
    added_scene_names = sorted(s.name for s in scenes)

    if dry_run:
        return SceneImportResult(
            dry_run=True, ok=True,
            imported_counts=counts,
            added_scene_names=added_scene_names,
            warnings=warnings,
        )

    def _row_of(s, **token_fields) -> dict:
        """token を名前空間化し dataset_id / source_token / is_user_created を付与する."""
        return _row(s, dataset_id, map_token, is_user_created=True, **token_fields)

    try:
        # 親 → 子の順に投入（logs → calibrated_sensors → ego_poses → scenes → samples → sample_data）
        counts["log"] = await _upsert_ignore(
            db, Log, [_row_of(s) for s in logs]
        )
        counts["calibrated_sensor"] = await _upsert_ignore(
            db, CalibratedSensor,
            [_row_of(s, sensor_token=map_token(s.sensor_token)) for s in css],
        )
        counts["ego_pose"] = await _upsert_ignore(
            db, EgoPose, [_row_of(s) for s in eps]
        )
        counts["scenes"] = await _upsert_ignore(
            db, Scene,
            [
                _row_of(
                    s,
                    log_token=map_token(s.log_token),
                    # first/last_sample_token は NOT NULL。空文字は "" のまま保つ
                    first_sample_token=map_token(s.first_sample_token) or "",
                    last_sample_token=map_token(s.last_sample_token) or "",
                )
                for s in scenes
            ],
        )
        # samples / sample_data: prev/next は自己参照 FK のため None で挿入 → UPDATE で補完
        counts["samples"] = await _upsert_ignore(
            db, Sample,
            [
                _row_of(s, scene_token=map_token(s.scene_token), prev=None, next=None)
                for s in samples
            ],
        )
        await _bulk_update(db, Sample, [
            {"token": map_token(s.token), "prev": map_token(s.prev), "next": map_token(s.next)}
            for s in samples if s.prev or s.next
        ])
        counts["sample_data"] = await _upsert_ignore(
            db, SampleData,
            [
                _row_of(
                    s,
                    sample_token=map_token(s.sample_token),
                    ego_pose_token=map_token(s.ego_pose_token),
                    calibrated_sensor_token=map_token(s.calibrated_sensor_token),
                    prev=None, next=None,
                )
                for s in sds
            ],
        )
        await _bulk_update(db, SampleData, [
            {"token": map_token(s.token), "prev": map_token(s.prev), "next": map_token(s.next)}
            for s in sds if s.prev or s.next
        ])
        await db.commit()
    except Exception:
        await db.rollback()
        logger.exception("scene import failed (rolled back)")
        raise

    logger.info("scene import: %s (warnings=%s)", counts, warnings)
    return SceneImportResult(
        dry_run=False, ok=True,
        imported_counts=counts,
        added_scene_names=added_scene_names,
        warnings=warnings,
    )
