"""エクスポート時の token 逆変換（名前空間化後 token → source_token）.

インポート時に token を uuid5(dataset_id | map_set_id, 元token) へ変換しているため
（app/json_conversion/tokens.py）、エクスポートをそのまま出すと元の nuScenes や
公開ベンチマーク結果と token で照合できない。ここで source 空間へ戻す。

なぜ json_conversion/tokens.py に置かないか:
    tokens.py は uuid と typing だけに依存する純粋モジュールで、to_nusc_db /
    to_map_db / scene_import_service から import される「下位」にある。
    逆変換は uuid5 を逆算できない以上 **規則ではなく DB ルックアップ** なので、
    ここに置くと純粋モジュールが models と AsyncSession を抱えて依存が逆流する。
    forward（規則）は tokens.py、reverse（DB 引き）は export 側、と分けている。

変換対象フィールドの決め方:
    「token で終わるフィールドは全て変換対象」を機械的に適用する。
    現在 builder が出力する token フィールドは以下の 18 種で、すべて下の
    is_token_key / is_token_list_key で拾える:
        token, log_token, log_tokens, first_sample_token, last_sample_token,
        scene_token, prev, next, sample_token, ego_pose_token,
        calibrated_sensor_token, sensor_token, category_token,
        first_annotation_token, last_annotation_token, instance_token,
        visibility_token, attribute_tokens
    prev / next だけは "_token" で終わらないため明示的に列挙する。
    非 token で誤爆するフィールドは無い（map.json の category は
    'semantic_prior' 固定文字列で "_token" で終わらない）。

source_token が NULL の行:
    ユーザーが編集で作ったレコード（annotation_edits / instance_edits。token は
    secrets.token_hex(16) で uuid5 ですらない）と map_meta（元 JSON に token が無い）。
    これらは辞書に載せず、呼び出し側の .get(t, t) で恒等フォールバックさせる。
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.annotation import Attribute, Category, Instance, SampleAnnotation, Visibility
from app.models.map import MapMeta
from app.models.scene import Log, Sample, Scene
from app.models.sensor import CalibratedSensor, EgoPose, SampleData, Sensor

# "_token" で終わらないがトークンであるフィールド
_SCALAR_TOKEN_KEYS = frozenset({"token", "prev", "next"})

# dataset スコープで source_token を持つテーブル。
# annotation_edits / instance_edits は source_token が常に NULL なので引かない。
_DATASET_SCOPED_MODELS = (
    Log, Scene, Sample,
    Sensor, CalibratedSensor, EgoPose, SampleData,
    Category, Attribute, Visibility, Instance, SampleAnnotation,
)

# IN 句 1 回あたりの token 数。token は PK なのでインデックスが効く。
_CHUNK_SIZE = 10_000


def is_token_key(key: str) -> bool:
    """スカラーの token フィールドか（token / prev / next / *_token）."""
    return key in _SCALAR_TOKEN_KEYS or key.endswith("_token")


def is_token_list_key(key: str) -> bool:
    """リストの token フィールドか（*_tokens。log_tokens / attribute_tokens）."""
    return key.endswith("_tokens")


def collect_tokens(records: dict[str, list[dict]]) -> set[str]:
    """出力レコード中に現れる全 token 値を集める（空文字は除く）."""
    tokens: set[str] = set()
    for rows in records.values():
        for record in rows:
            for key, value in record.items():
                if is_token_key(key):
                    if isinstance(value, str) and value:
                        tokens.add(value)
                elif is_token_list_key(key) and isinstance(value, list):
                    tokens.update(v for v in value if isinstance(v, str) and v)
    return tokens


async def build_source_token_map(
    db: AsyncSession,
    dataset_id: str,
    map_set_id: str | None,
    tokens: set[str],
) -> dict[str, str]:
    """{名前空間化後 token: source_token} を返す.

    source_token が NULL の行は **含めない**（呼び出し側で恒等フォールバックさせる）。

    データセット全体を辞書化せず、出力に実際に現れた token だけを引く。
    trainval は ego_poses だけで 263 万行あり、単一シーンの export のために
    全件を載せる意味がないため。
    全件エクスポート（scene_token=None）では token 集合が数百万件になりチャンク数が
    増えるが、この経路は build_sample_annotation_records の N+1 で元から実用外
    （test_export_all_returns_200_zip がその理由で無効化されている）。

    ego_poses と sample_data は nuScenes の仕様上 source_token を共有するが
    （sample_data.token == sample_data.ego_pose_token）、共有しているのは
    「同じ source_token」なので、どちらの行から引いても値は同じでフラットな
    辞書でも曖昧にならない。
    """
    token_map: dict[str, str] = {}
    if not tokens:
        return token_map

    ordered = list(tokens)
    for start in range(0, len(ordered), _CHUNK_SIZE):
        chunk = ordered[start:start + _CHUNK_SIZE]

        for model in _DATASET_SCOPED_MODELS:
            rows = await db.execute(
                select(model.token, model.source_token).where(
                    model.dataset_id == dataset_id,
                    model.token.in_(chunk),
                    model.source_token.is_not(None),
                )
            )
            token_map.update(rows.all())

        # マップ系だけ dataset ではなく map_set にスコープする
        if map_set_id is not None:
            rows = await db.execute(
                select(MapMeta.token, MapMeta.source_token).where(
                    MapMeta.map_set_id == map_set_id,
                    MapMeta.token.in_(chunk),
                    MapMeta.source_token.is_not(None),
                )
            )
            token_map.update(rows.all())

    return token_map


def translate_records(
    records: dict[str, list[dict]], token_map: dict[str, str]
) -> dict[str, list[dict]]:
    """全ファイル・全レコードの token フィールドを一括変換する.

    builder 側には手を入れず、組み立て済みのレコードをキー名ルールで走査する。
    変換漏れが起きないこと（= 参照整合性が保たれること）は
    tests/integration/test_api_export.py の参照閉包テストで担保する。
    """
    if not token_map:
        return records
    return {
        filename: [_translate_record(r, token_map) for r in rows]
        for filename, rows in records.items()
    }


def _translate_record(record: dict, token_map: dict[str, str]) -> dict:
    out: dict = {}
    for key, value in record.items():
        if is_token_key(key) and isinstance(value, str) and value:
            out[key] = token_map.get(value, value)
        elif is_token_list_key(key) and isinstance(value, list):
            out[key] = [
                token_map.get(v, v) if isinstance(v, str) else v for v in value
            ]
        else:
            out[key] = value
    return out
