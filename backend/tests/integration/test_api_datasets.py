"""Integration tests for dataset / map-set API endpoints.

エンドポイント対象:
  GET /api/v1/datasets
  GET /api/v1/datasets/{dataset_id}
  GET /api/v1/map-sets
"""
from httpx import AsyncClient

from tests.conftest import _TEST_DATASET_ID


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
