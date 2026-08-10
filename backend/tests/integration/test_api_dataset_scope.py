"""読み取り / 書き込み経路の dataset スコープ化（Step 2）の統合テスト.

検証すること:
  1. dataset を含まない URL は到達不能（既定データセットへのフォールバックが無い）
  2. 不明な dataset_id は 404
  3. 他データセットの token を指定した GET / PATCH / DELETE は 404 で、
     存在しない token と detail が区別できない
  4. マージ処理（sample_annotations + annotation_edits）が dataset で閉じている
"""
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.annotation import SampleAnnotation
from app.models.annotation_edit import AnnotationEdit

from tests.conftest import (
    _ANN_SAMPLE_TOKEN,
    _ANN_TOKEN_1,
    _LGCAT_SAMPLE_TOKENS,
    _LGCAT_SCENE_TOKEN,
    _TEST_DATASET_ID,
    api_url,
)

_UNKNOWN_DATASET_ID = "00000000-0000-4000-8000-00000000dead"

# dataset スコープの代表エンドポイント。
# api_url() に渡すと新形式（/api/v1/datasets/{id}/...）に、
# 生のまま使うと「dataset を含まない URL」になるので、両方のテストの入力に使える。
_SCOPED_PATHS = [
    "/api/v1/scenes",
    "/api/v1/annotations",
    "/api/v1/instances",
    "/api/v1/sensors",
    "/api/v1/calibrated-sensors",
    "/api/v1/ego-poses",
    "/api/v1/logs",
    "/api/v1/categories",
    "/api/v1/attributes",
    "/api/v1/visibilities",
    "/api/v1/maps",
    "/api/v1/export/nuscenes",
    f"/api/v1/scenes/{_LGCAT_SCENE_TOKEN}",
    f"/api/v1/scenes/{_LGCAT_SCENE_TOKEN}/samples",
    f"/api/v1/scenes/{_LGCAT_SCENE_TOKEN}/ego-poses",
    f"/api/v1/samples/{_LGCAT_SAMPLE_TOKENS[0]}",
    f"/api/v1/samples/{_LGCAT_SAMPLE_TOKENS[0]}/annotations",
    f"/api/v1/samples/{_LGCAT_SAMPLE_TOKENS[0]}/sensor-data",
    f"/api/v1/samples/{_LGCAT_SAMPLE_TOKENS[0]}/instances",
]


@pytest.mark.parametrize("path", _SCOPED_PATHS)
async def test_path_without_dataset_is_unreachable(client: AsyncClient, path: str):
    """dataset を含まない URL にはルートが無く、既定データセットへも落ちないこと。

    dataset_id がクエリだった頃はこれが 422（必須クエリ欠落）だったが、
    パス方式では /api/v1/scenes というルート自体が存在しないため 404 になる。
    旧形式の URL（?dataset_id=...）も同じ理由で 404 に落ちる。
    """
    resp = await client.get(path)
    assert resp.status_code == 404, f"{path} → {resp.status_code}"

    legacy = await client.get(f"{path}{'&' if '?' in path else '?'}dataset_id={_TEST_DATASET_ID}")
    assert legacy.status_code == 404, f"{path}(legacy) → {legacy.status_code}"


@pytest.mark.parametrize("path", _SCOPED_PATHS)
async def test_unknown_dataset_id_returns_404(client: AsyncClient, path: str):
    resp = await client.get(api_url(path, _UNKNOWN_DATASET_ID))
    assert resp.status_code == 404, f"{path} → {resp.status_code}"


# ── 他データセットの token は見えない ────────────────────────────────────────

async def test_scene_of_other_dataset_returns_404(
    client: AsyncClient, log_and_scene, other_dataset: str
):
    resp = await client.get(api_url(f"/api/v1/scenes/{_LGCAT_SCENE_TOKEN}", other_dataset))
    assert resp.status_code == 404


async def test_sample_of_other_dataset_returns_404(
    client: AsyncClient, log_and_scene, other_dataset: str
):
    resp = await client.get(
        api_url(f"/api/v1/samples/{_LGCAT_SAMPLE_TOKENS[0]}", other_dataset)
    )
    assert resp.status_code == 404


async def test_scene_list_excludes_other_dataset(
    client: AsyncClient, log_and_scene, other_dataset: str
):
    """一覧にも他データセットの scene は出ない。"""
    resp = await client.get(api_url("/api/v1/scenes?limit=500", other_dataset))
    assert resp.status_code == 200
    tokens = {s["token"] for s in resp.json()["items"]}
    assert _LGCAT_SCENE_TOKEN not in tokens


async def test_unknown_and_cross_dataset_token_are_indistinguishable(
    client: AsyncClient, sample_annotation: SampleAnnotation, other_dataset: str
):
    """「存在しない」と「別データセットに存在する」で応答を区別しないこと。"""
    cross = await client.get(api_url(f"/api/v1/annotations/{_ANN_TOKEN_1}", other_dataset))
    missing = await client.get(
        api_url("/api/v1/annotations/ann-does-not-exist-000", other_dataset)
    )
    assert cross.status_code == missing.status_code == 404
    assert cross.json()["detail"] == missing.json()["detail"]


# ── 書き込み系のガード ────────────────────────────────────────────────────────

async def test_patch_annotation_of_other_dataset_returns_404(
    client: AsyncClient, sample_annotation: SampleAnnotation, other_dataset: str
):
    resp = await client.patch(
        api_url(f"/api/v1/annotations/{_ANN_TOKEN_1}", other_dataset),
        json={"translation": [1.0, 2.0, 3.0]},
    )
    assert resp.status_code == 404


async def test_delete_annotation_of_other_dataset_returns_404(
    client: AsyncClient, sample_annotation: SampleAnnotation, other_dataset: str
):
    resp = await client.delete(api_url(f"/api/v1/annotations/{_ANN_TOKEN_1}", other_dataset))
    assert resp.status_code == 404


async def test_post_annotation_to_other_dataset_sample_returns_404(
    client: AsyncClient, sample_annotation: SampleAnnotation, other_dataset: str
):
    """他データセットの sample_token に新規 BBox を追加できないこと。"""
    resp = await client.post(
        api_url("/api/v1/annotations", other_dataset),
        json={
            "sample_token":   _ANN_SAMPLE_TOKEN,
            "instance_token": sample_annotation.instance_token,
            "translation":    [1.0, 2.0, 3.0],
            "rotation":       [1.0, 0.0, 0.0, 0.0],
            "size":           [1.0, 1.0, 1.0],
        },
    )
    assert resp.status_code == 404


async def test_delete_scene_of_other_dataset_returns_404(
    client: AsyncClient, log_and_scene, other_dataset: str
):
    resp = await client.delete(api_url(f"/api/v1/scenes/{_LGCAT_SCENE_TOKEN}", other_dataset))
    assert resp.status_code == 404


async def test_patch_annotation_in_own_dataset_still_works(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    """正しいデータセットでの編集は従来どおり通ること。"""
    resp = await client.patch(
        api_url(f"/api/v1/annotations/{_ANN_TOKEN_1}"),
        json={"translation": [9.0, 9.0, 9.0]},
    )
    assert resp.status_code == 200
    assert resp.json()["translation"] == [9.0, 9.0, 9.0]


# ── マージ処理の dataset スコープ ─────────────────────────────────────────────

async def test_annotation_list_ignores_other_dataset_edits(
    client: AsyncClient,
    db_session: AsyncSession,
    sample_annotation: SampleAnnotation,
    other_dataset: str,
):
    """他データセットの delete edit で自分の total / items が減らないこと。

    base（sample_annotations）だけ絞って edits を絞らないと、
    他データセットの delete edit が「削除済み」として効いてしまう。
    """
    before = await client.get(api_url("/api/v1/annotations?limit=500"))
    before_total = before.json()["total"]
    before_tokens = {a["token"] for a in before.json()["items"]}
    assert _ANN_TOKEN_1 in before_tokens

    # 別データセットに、同じ base_token を指す delete edit を作る
    db_session.add(AnnotationEdit(
        token="annedit-crossds-del-001",
        dataset_id=other_dataset,
        base_token=_ANN_TOKEN_1,
        edit_type="delete",
        sample_token=_ANN_SAMPLE_TOKEN,
        instance_token=sample_annotation.instance_token,
        version=1,
    ))
    await db_session.flush()

    after = await client.get(api_url("/api/v1/annotations?limit=500"))
    assert after.json()["total"] == before_total
    assert _ANN_TOKEN_1 in {a["token"] for a in after.json()["items"]}


async def test_sample_annotations_ignore_other_dataset_edits(
    client: AsyncClient,
    db_session: AsyncSession,
    sample_annotation: SampleAnnotation,
    other_dataset: str,
):
    """GET /samples/{token}/annotations も edits を dataset で絞ること。"""
    db_session.add(AnnotationEdit(
        token="annedit-crossds-del-002",
        dataset_id=other_dataset,
        base_token=_ANN_TOKEN_1,
        edit_type="delete",
        sample_token=_ANN_SAMPLE_TOKEN,
        instance_token=sample_annotation.instance_token,
        version=1,
    ))
    await db_session.flush()

    resp = await client.get(api_url(f"/api/v1/samples/{_ANN_SAMPLE_TOKEN}/annotations"))
    assert resp.status_code == 200
    assert _ANN_TOKEN_1 in {a["token"] for a in resp.json()}


async def test_categories_are_scoped_to_dataset(
    client: AsyncClient, sample_annotation: SampleAnnotation, other_dataset: str
):
    """categories は dataset ごとに分かれる（他データセットのものは出ない）。"""
    own   = await client.get(api_url("/api/v1/categories", _TEST_DATASET_ID))
    other = await client.get(api_url("/api/v1/categories", other_dataset))
    assert own.status_code == other.status_code == 200
    own_tokens = {c["token"] for c in own.json()}
    assert sample_annotation.instance_token is not None
    assert own_tokens and not (own_tokens & {c["token"] for c in other.json()})
