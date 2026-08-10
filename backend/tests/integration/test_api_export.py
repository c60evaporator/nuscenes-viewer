"""Integration tests for nuScenes export API.

GET /api/v1/datasets/{dataset_id}/export/nuscenes[/{scene_token}] を検証する.

token 空間に注意:
  URL の scene_token は常に **DB の token**（名前空間化後）で指定する。
  一方、出力 JSON の token は token_format によって変わり、既定は source_token。
  そのため「URL は _SCENE_TOKEN / 期待値は source_of(_SCENE_TOKEN)」という
  非対称な書き方になる。
"""
import io
import json
import zipfile

from httpx import AsyncClient

from app.models.annotation import SampleAnnotation
from tests.conftest import api_url, source_of


_EXPECTED_FILES = {
    'sample_annotation.json', 'instance.json', 'category.json',
    'attribute.json', 'visibility.json', 'sample.json', 'scene.json',
    'sample_data.json', 'calibrated_sensor.json', 'ego_pose.json',
    'log.json', 'map.json', 'sensor.json',
}

_ANN_TOKEN    = "ann-anntest-001"
_SCENE_TOKEN  = "scene-anntest-001"
_SAMPLE_TOKEN = "sample-anntest-001"
_INST_TOKEN   = "inst-anntest-001"

# 出力 JSON 側の期待値（既定の token_format=source）
_SRC_ANN_TOKEN   = source_of(_ANN_TOKEN)
_SRC_SCENE_TOKEN = source_of(_SCENE_TOKEN)


def _files(resp) -> dict[str, list[dict]]:
    """ZIP レスポンスを {ファイル名: レコード list} に展開する."""
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        return {
            name: json.loads(zf.read(name))
            for name in zf.namelist() if name.endswith('.json')
        }


# ── 基本動作 ──────────────────────────────────────────────────────────────────

async def test_export_scene_returns_200_zip(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """シーン export → 200 + ZIP レスポンス."""
    resp = await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}'))
    assert resp.status_code == 200
    assert 'application/zip' in resp.headers['content-type']


async def test_export_scene_zip_contains_all_13_files(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """ZIP に 13 ファイルが含まれる."""
    resp = await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}'))
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = set(zf.namelist()) - {'WARNINGS.txt'}
    assert names == _EXPECTED_FILES


async def test_export_scene_sample_annotation_contains_original(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """編集なし → sample_annotation.json に元の annotation が含まれる."""
    resp = await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}'))
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        anns = json.loads(zf.read('sample_annotation.json'))
    tokens = [a['token'] for a in anns]
    assert _SRC_ANN_TOKEN in tokens


# ── 編集反映 ─────────────────────────────────────────────────────────────────

async def test_export_reflects_modify_edit(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """PATCH 後 → export に編集値が反映される."""
    patch_resp = await client.patch(
        api_url(f'/api/v1/annotations/{_ANN_TOKEN}'),
        json={'translation': [99.0, 88.0, 77.0]},
    )
    assert patch_resp.status_code == 200

    resp = await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}'))
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        anns = json.loads(zf.read('sample_annotation.json'))
    target = next((a for a in anns if a['token'] == _SRC_ANN_TOKEN), None)
    assert target is not None
    assert target['translation'] == [99.0, 88.0, 77.0]


async def test_export_excludes_deleted_annotation(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """DELETE 後 → annotation が export から除外される."""
    del_resp = await client.delete(api_url(f'/api/v1/annotations/{_ANN_TOKEN}'))
    assert del_resp.status_code == 204

    resp = await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}'))
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        anns = json.loads(zf.read('sample_annotation.json'))
    tokens = [a['token'] for a in anns]
    assert _SRC_ANN_TOKEN not in tokens


async def test_export_includes_added_annotation(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """POST (add) 後 → 追加した annotation が export に含まれる."""
    post_resp = await client.post(
        api_url('/api/v1/annotations'),
        json={
            'sample_token':     _SAMPLE_TOKEN,
            'instance_token':   _INST_TOKEN,
            'translation':      [10.0, 20.0, 1.5],
            'rotation':         [1.0, 0.0, 0.0, 0.0],
            'size':             [2.0, 4.0, 1.5],
            'attribute_tokens': [],
        },
    )
    assert post_resp.status_code == 201
    added_token = post_resp.json()['token']

    resp = await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}'))
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        anns = json.loads(zf.read('sample_annotation.json'))
    tokens = [a['token'] for a in anns]
    assert added_token in tokens


# ── 全シーン export ───────────────────────────────────────────────────────────
# 時間がかかりすぎるため一旦コメントアウト. 必要に応じて再度有効化すること.
# async def test_export_all_returns_200_zip(
#     client: AsyncClient, sample_annotation: SampleAnnotation
# ):
#     """全シーン export → 200 + ZIP."""
#     resp = await client.get(api_url('/api/v1/export/nuscenes'))
#     assert resp.status_code == 200
#     assert 'application/zip' in resp.headers['content-type']


# ── エラーケース ──────────────────────────────────────────────────────────────

async def test_export_nonexistent_scene_returns_404(client: AsyncClient):
    """存在しない scene_token → 404."""
    resp = await client.get(api_url('/api/v1/export/nuscenes/nonexistent-token-xxx'))
    assert resp.status_code == 404


# ── dataset スコープ ──────────────────────────────────────────────────────────

async def test_export_scene_of_other_dataset_returns_404(
    client: AsyncClient, sample_annotation: SampleAnnotation, other_dataset: str
):
    """他データセットの scene_token はエクスポートできないこと。"""
    resp = await client.get(
        api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}', other_dataset)
    )
    assert resp.status_code == 404


async def test_export_all_is_scoped_to_dataset(
    client: AsyncClient, sample_annotation: SampleAnnotation, other_dataset: str
):
    """全件エクスポートも指定データセットに閉じること（他データセットの scene は入らない）。"""
    own   = await client.get(api_url('/api/v1/export/nuscenes'))
    other = await client.get(api_url('/api/v1/export/nuscenes', other_dataset))
    assert own.status_code == other.status_code == 200

    def scene_tokens(resp) -> set[str]:
        zf = zipfile.ZipFile(io.BytesIO(resp.content))
        return {s['token'] for s in json.loads(zf.read('scene.json'))}

    assert _SRC_SCENE_TOKEN in scene_tokens(own)
    assert _SRC_SCENE_TOKEN not in scene_tokens(other)


async def test_export_counts_match_dataset_contents(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """scene.json / sample.json の件数が、その dataset の API 件数と一致すること。"""
    scenes_resp = await client.get(api_url('/api/v1/scenes?limit=500'))
    export_resp = await client.get(api_url('/api/v1/export/nuscenes'))
    zf = zipfile.ZipFile(io.BytesIO(export_resp.content))

    assert len(json.loads(zf.read('scene.json'))) == scenes_resp.json()['total']

    samples_resp = await client.get(api_url(f'/api/v1/scenes/{_SCENE_TOKEN}/samples'))
    exported_samples = [
        s for s in json.loads(zf.read('sample.json')) if s['scene_token'] == _SRC_SCENE_TOKEN
    ]
    assert len(exported_samples) == len(samples_resp.json())


async def test_export_ignores_other_dataset_annotation_edits(
    client: AsyncClient, db_session, sample_annotation: SampleAnnotation, other_dataset: str
):
    """他データセットの delete edit がエクスポート結果から annotation を消さないこと。"""
    from app.models.annotation_edit import AnnotationEdit

    db_session.add(AnnotationEdit(
        token="annedit-export-crossds-001",
        dataset_id=other_dataset,
        base_token=_ANN_TOKEN,
        edit_type="delete",
        sample_token=_SAMPLE_TOKEN,
        instance_token=_INST_TOKEN,
        version=1,
    ))
    await db_session.flush()

    resp = await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}'))
    zf = zipfile.ZipFile(io.BytesIO(resp.content))
    tokens = {a['token'] for a in json.loads(zf.read('sample_annotation.json'))}
    assert _SRC_ANN_TOKEN in tokens


# ── token_format ──────────────────────────────────────────────────────────────

async def test_default_format_emits_source_tokens(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """token_format 省略時は source_token で出力されること（既定 = source）。"""
    resp  = await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}'))
    files = _files(resp)

    scene = next(s for s in files['scene.json'] if s['token'] == _SRC_SCENE_TOKEN)
    assert scene['log_token']          == source_of("log-anntest-001")
    assert scene['first_sample_token'] == source_of(_SAMPLE_TOKEN)

    # DB の token（名前空間化後）は 1 つも漏れていないこと
    assert _SCENE_TOKEN not in {s['token'] for s in files['scene.json']}


async def test_internal_format_emits_db_tokens(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """token_format=internal は名前空間化後の token をそのまま出すこと。"""
    resp  = await client.get(
        api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}?token_format=internal')
    )
    files = _files(resp)

    tokens = {s['token'] for s in files['scene.json']}
    assert _SCENE_TOKEN in tokens
    assert _SRC_SCENE_TOKEN not in tokens

    ann_tokens = {a['token'] for a in files['sample_annotation.json']}
    assert _ANN_TOKEN in ann_tokens


async def test_internal_format_zip_filename_is_distinguishable(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """internal は取り違えると再インポートで二重変換になるのでファイル名で区別する。"""
    src = await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}'))
    itn = await client.get(
        api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}?token_format=internal')
    )
    assert '_internal.zip' not in src.headers['content-disposition']
    assert '_internal.zip' in itn.headers['content-disposition']


async def test_invalid_token_format_returns_422(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    resp = await client.get(
        api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}?token_format=bogus')
    )
    assert resp.status_code == 422


# ── 参照閉包（変換漏れ検出の本命） ────────────────────────────────────────────

# 参照フィールド → 参照先ファイル
_REFERENCES = [
    ('scene.json',             'log_token',               'log.json'),
    ('scene.json',             'first_sample_token',      'sample.json'),
    ('scene.json',             'last_sample_token',       'sample.json'),
    ('sample.json',            'scene_token',             'scene.json'),
    ('sample.json',            'prev',                    'sample.json'),
    ('sample.json',            'next',                    'sample.json'),
    ('sample_data.json',       'sample_token',            'sample.json'),
    ('sample_data.json',       'ego_pose_token',          'ego_pose.json'),
    ('sample_data.json',       'calibrated_sensor_token', 'calibrated_sensor.json'),
    ('sample_data.json',       'prev',                    'sample_data.json'),
    ('sample_data.json',       'next',                    'sample_data.json'),
    ('calibrated_sensor.json', 'sensor_token',            'sensor.json'),
    ('instance.json',          'category_token',          'category.json'),
    ('instance.json',          'first_annotation_token',  'sample_annotation.json'),
    ('instance.json',          'last_annotation_token',   'sample_annotation.json'),
    ('sample_annotation.json', 'sample_token',            'sample.json'),
    ('sample_annotation.json', 'instance_token',          'instance.json'),
    ('sample_annotation.json', 'visibility_token',        'visibility.json'),
    ('sample_annotation.json', 'prev',                    'sample_annotation.json'),
    ('sample_annotation.json', 'next',                    'sample_annotation.json'),
]

_LIST_REFERENCES = [
    ('map.json',               'log_tokens',              'log.json'),
    ('sample_annotation.json', 'attribute_tokens',        'attribute.json'),
]


def _assert_referentially_closed(files: dict[str, list[dict]]) -> None:
    """空でない全 token 参照が、参照先ファイルの token 集合に含まれること。

    変換漏れのフィールドがあると、そこだけ別の token 空間の値が残り、
    参照先を見失うのでこのアサートで落ちる。
    """
    token_sets = {name: {r['token'] for r in rows} for name, rows in files.items()}

    for src_file, field, dst_file in _REFERENCES:
        for record in files[src_file]:
            value = record.get(field)
            if value:
                assert value in token_sets[dst_file], (
                    f"{src_file}.{field}='{value}' が {dst_file} に存在しません"
                )

    for src_file, field, dst_file in _LIST_REFERENCES:
        for record in files[src_file]:
            for value in record.get(field) or []:
                assert value in token_sets[dst_file], (
                    f"{src_file}.{field} の '{value}' が {dst_file} に存在しません"
                )


async def test_source_export_is_referentially_closed(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    resp = await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}'))
    _assert_referentially_closed(_files(resp))


async def test_internal_export_is_referentially_closed(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    resp = await client.get(
        api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}?token_format=internal')
    )
    _assert_referentially_closed(_files(resp))


# ── source_token を持たないレコード（ユーザー追加分） ─────────────────────────

async def test_user_added_annotation_keeps_internal_token(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """source_token が NULL の追加 annotation は名前空間化後の token のまま出ること。

    NULL を出力して JSON を壊さないこと、および混在しても参照が閉じることを確認する。
    """
    post_resp = await client.post(
        api_url('/api/v1/annotations'),
        json={
            'sample_token':     _SAMPLE_TOKEN,
            'instance_token':   _INST_TOKEN,
            'translation':      [10.0, 20.0, 1.5],
            'rotation':         [1.0, 0.0, 0.0, 0.0],
            'size':             [2.0, 4.0, 1.5],
            'attribute_tokens': [],
        },
    )
    assert post_resp.status_code == 201
    added_token = post_resp.json()['token']

    files = _files(await client.get(api_url(f'/api/v1/export/nuscenes/{_SCENE_TOKEN}')))
    added = next(a for a in files['sample_annotation.json'] if a['token'] == added_token)

    # 自身の token は恒等フォールバック、参照先は source へ変換される
    assert added['token']          == added_token
    assert added['sample_token']   == source_of(_SAMPLE_TOKEN)
    assert added['instance_token'] == source_of(_INST_TOKEN)

    # 変換済みと未変換が混在しても参照は閉じたまま
    _assert_referentially_closed(files)
    assert all(a['token'] for a in files['sample_annotation.json'])
