"""Integration tests for dataset / map-set API endpoints.

エンドポイント対象:
  GET /api/v1/datasets
  GET /api/v1/datasets/{dataset_id}
  GET /api/v1/datasets/{dataset_id}/stats
  GET /api/v1/map-sets
"""
from httpx import AsyncClient

from app.models.annotation import SampleAnnotation
from tests.conftest import _TEST_DATASET_ID, api_url


async def test_list_datasets_returns_200(client: AsyncClient, dataset: dict[str, str]):
    resp = await client.get("/api/v1/datasets?limit=500")
    assert resp.status_code == 200
    assert set(resp.json().keys()) >= {"total", "limit", "offset", "items"}


async def test_list_datasets_includes_map_set_name(client: AsyncClient, dataset: dict[str, str]):
    """map_set 紐付け済みのデータセットは map_set_id と map_set_name の両方を返す。"""
    resp = await client.get("/api/v1/datasets?limit=500")
    item = next(i for i in resp.json()["items"] if i["id"] == _TEST_DATASET_ID)
    assert item["map_set_id"] == dataset["map_set_id"]
    assert item["map_set_name"] == "test-map-set"


async def test_list_datasets_null_map_set(client: AsyncClient, dataset_without_map_set: str):
    """マップ未紐付けは map_set_id / map_set_name とも null。"""
    resp = await client.get("/api/v1/datasets?limit=500")
    item = next(i for i in resp.json()["items"] if i["id"] == dataset_without_map_set)
    assert item["map_set_id"] is None
    assert item["map_set_name"] is None


async def test_get_dataset_by_id(client: AsyncClient, dataset: dict[str, str]):
    resp = await client.get(f"/api/v1/datasets/{_TEST_DATASET_ID}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "test-dataset"
    assert body["map_set_name"] == "test-map-set"


async def test_get_dataset_unknown_returns_404(client: AsyncClient, dataset: dict[str, str]):
    resp = await client.get("/api/v1/datasets/00000000-0000-4000-8000-00000000dead")
    assert resp.status_code == 404


async def test_list_map_sets(client: AsyncClient, dataset: dict[str, str]):
    resp = await client.get("/api/v1/map-sets?limit=500")
    assert resp.status_code == 200
    names = {i["name"] for i in resp.json()["items"]}
    assert "test-map-set" in names


# ── GET /api/v1/datasets/{dataset_id}/stats ───────────────────────────────────
#
# 各件数は対応する一覧エンドポイントの total と一致する定義。
# fixture の中身:
#   log_and_scene      Log×1(boston-seaport) / Scene×1 / Sample×3 / Sensor×1(LIDAR_TOP)
#   sample_annotation  Log×1 / Scene×1 / Sample×1 / Category×1 / Instance×1 / Annotation×2

async def test_stats_counts_from_log_and_scene(
    client: AsyncClient, log_and_scene, dataset: dict[str, str]
):
    resp = await client.get(f"/api/v1/datasets/{_TEST_DATASET_ID}/stats")
    assert resp.status_code == 200
    body = resp.json()
    assert body["scene_count"]     == 1
    assert body["sample_count"]    == 3
    assert body["log_count"]       == 1
    assert body["locations"]       == ["boston-seaport"]
    assert body["sensor_channels"] == ["LIDAR_TOP"]
    assert body["map_set_name"]    == "test-map-set"


async def test_stats_annotation_and_instance_counts(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    resp = await client.get(f"/api/v1/datasets/{_TEST_DATASET_ID}/stats")
    assert resp.status_code == 200
    body = resp.json()
    assert body["annotation_count"] == 2
    assert body["instance_count"]   == 1


async def test_stats_annotation_count_includes_add_edit(
    client: AsyncClient, annotation_edit_add
):
    """add edit は 1 件として加算される（一覧の total と同じ扱い）。"""
    resp = await client.get(f"/api/v1/datasets/{_TEST_DATASET_ID}/stats")
    assert resp.json()["annotation_count"] == 3


async def test_stats_annotation_count_matches_list_total(
    client: AsyncClient, annotation_edit_add
):
    """統計値が GET /annotations の total と一致すること（画面間で数字が割れない）。"""
    stats = await client.get(f"/api/v1/datasets/{_TEST_DATASET_ID}/stats")
    lst   = await client.get(api_url("/api/v1/annotations?limit=500"))
    assert stats.json()["annotation_count"] == lst.json()["total"]


async def test_stats_instance_count_matches_list_total(
    client: AsyncClient, sample_annotation: SampleAnnotation
):
    stats = await client.get(f"/api/v1/datasets/{_TEST_DATASET_ID}/stats")
    lst   = await client.get(api_url("/api/v1/instances?limit=500"))
    assert stats.json()["instance_count"] == lst.json()["total"]


async def test_stats_without_map_set(client: AsyncClient, dataset_without_map_set: str):
    """マップ未紐付けは map_set_name が null、統計は 0 件で返ること。"""
    resp = await client.get(f"/api/v1/datasets/{dataset_without_map_set}/stats")
    assert resp.status_code == 200
    body = resp.json()
    assert body["map_set_name"] is None
    assert body["scene_count"] == 0
    assert body["locations"] == []


async def test_stats_is_scoped_to_dataset(
    client: AsyncClient, sample_annotation: SampleAnnotation, other_dataset: str
):
    """他データセットのレコードが混ざらないこと。"""
    resp = await client.get(f"/api/v1/datasets/{other_dataset}/stats")
    assert resp.status_code == 200
    body = resp.json()
    assert body["annotation_count"] == 0
    assert body["instance_count"]   == 0
    assert body["scene_count"]      == 0


async def test_stats_unknown_dataset_returns_404(client: AsyncClient, dataset: dict[str, str]):
    resp = await client.get("/api/v1/datasets/00000000-0000-4000-8000-00000000dead/stats")
    assert resp.status_code == 404
