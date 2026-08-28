"""Integration tests for sensor-data / basemap / instances endpoints.

テストデータの依存関係:
  - 実ファイルに依存するテスト（basemap / image / pointcloud）は
    ファイルが存在しない環境で自動的に pytest.skip する
  - instances アノテーションテストは DB の実 NuScenes データを使用
  - real_lidar_sample_data_token / real_camera_sample_data_token fixtures で
    ファイル存在確認 → スキップ制御

エンドポイント対象:
  GET /api/v1/maps/{location}/basemap
  GET /api/v1/samples/{token}/sensor-data
  GET /api/v1/sensor-data/{token}/image
  GET /api/v1/sensor-data/{token}/pointcloud
  GET /api/v1/instances/{token}/annotations
  GET /api/v1/instances/{token}/best-camera
"""
from io import BytesIO
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.lib.paths import resolve_data_path
from app.models.map import MapMeta
from app.models.map_set import MapSet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset

from tests.conftest import api_url

# ── 実際に annotations が多い Instance（本番 NuScenes データ） ────────────────
# conftest.py の real_instance_and_sample fixture で動的に取得するが、
# best-camera の「複数 sample で各 200 が返る」テスト用にハードコード。
_MULTI_ANN_INSTANCE_TOKEN = "c56ebf9c16dc44b8b9cd34fb79f40bc6"
_MULTI_ANN_SAMPLE_TOKENS = [
    "2578329fc3ae484bb23ef766808f4be5",
    "5c85640c10d9485c86bf6eb44778c002",
]

# ── basemap テスト用ロケーション ──────────────────────────────────────────────
_ALL_LOCATIONS = [
    "boston-seaport",
    "singapore-onenorth",
    "singapore-hollandvillage",
    "singapore-queenstown",
]


_BASEMAP_FILENAMES: dict[str, str] = {
    "boston-seaport":           "36092f0b03a857c6a3403e25b4b7aab3.png",
    "singapore-hollandvillage": "37819e65e09e5547b8a3ceaefba56bb2.png",
    "singapore-onenorth":       "53992ee3023e5494b90c316c183be829.png",
    "singapore-queenstown":     "93406b464a165eaba6d9de76ca09f5da.png",
}


def _basemap_path(map_set_root: str, location: str) -> Path:
    """basemap PNG の実パス。map_set.dataroot 起点で解決する（dataset.dataroot ではない）。"""
    filename = _BASEMAP_FILENAMES.get(location, f"{location}.png")
    return resolve_data_path(map_set_root, f"maps/{filename}")


def _skip_if_no_basemap(map_set_root: str, location: str) -> None:
    path = _basemap_path(map_set_root, location)
    if not path.exists():
        pytest.skip(f"Basemap file not found: {path}")


@pytest.fixture
async def real_map_dataset_id(db_session: AsyncSession) -> str:
    """実データが入っている（map_set 紐付け済みの）データセット ID.

    basemap は dataset_id 必須かつ「その dataset の map_set にある location」しか
    返さないため、実データのある環境でのみ実行する。
    """
    result = await db_session.execute(
        select(Dataset.id)
        .join(MapMeta, MapMeta.map_set_id == Dataset.map_set_id)
        .limit(1)
    )
    dataset_id = result.scalar_one_or_none()
    if dataset_id is None:
        pytest.skip("map_set 紐付け済みのデータセットが DB にありません")
    return dataset_id


@pytest.fixture
async def real_map_set_dataroot(db_session: AsyncSession, real_map_dataset_id: str) -> str:
    """real_map_dataset_id が参照する map_set の dataroot.

    basemap の実ファイルは map_set.dataroot 起点で解決するため、
    dataset を決めたのと同じクエリ結果から引く（別々に引くとずれる可能性がある）。
    """
    dataroot = await db_session.scalar(
        select(MapSet.dataroot)
        .join(Dataset, Dataset.map_set_id == MapSet.id)
        .where(Dataset.id == real_map_dataset_id)
    )
    if dataroot is None:
        pytest.skip("map_set が見つかりません")
    return dataroot


# ── GET /api/v1/maps/{location}/basemap ───────────────────────────────────────

async def test_basemap_returns_200(client: AsyncClient, real_map_dataset_id: str, real_map_set_dataroot: str):
    _skip_if_no_basemap(real_map_set_dataroot, "boston-seaport")
    resp = await client.get(api_url("/api/v1/maps/boston-seaport/basemap", real_map_dataset_id))
    assert resp.status_code == 200


async def test_basemap_content_type_is_png(client: AsyncClient, real_map_dataset_id: str, real_map_set_dataroot: str):
    _skip_if_no_basemap(real_map_set_dataroot, "boston-seaport")
    resp = await client.get(api_url("/api/v1/maps/boston-seaport/basemap", real_map_dataset_id))
    assert resp.headers["content-type"].startswith("image/png")


async def test_basemap_body_not_empty(client: AsyncClient, real_map_dataset_id: str, real_map_set_dataroot: str):
    _skip_if_no_basemap(real_map_set_dataroot, "boston-seaport")
    resp = await client.get(api_url("/api/v1/maps/boston-seaport/basemap", real_map_dataset_id))
    assert len(resp.content) > 0


@pytest.mark.parametrize("location", _ALL_LOCATIONS)
async def test_basemap_all_locations_return_200(client: AsyncClient, location: str, real_map_dataset_id: str, real_map_set_dataroot: str):
    """実在する全 4 ロケーションで 200 が返ること。"""
    _skip_if_no_basemap(real_map_set_dataroot, location)
    resp = await client.get(api_url(f"/api/v1/maps/{location}/basemap", real_map_dataset_id))
    assert resp.status_code == 200


async def test_basemap_unknown_location_returns_404(client: AsyncClient, real_map_dataset_id: str):
    resp = await client.get(api_url("/api/v1/maps/unknown-location-xyz/basemap", real_map_dataset_id))
    assert resp.status_code == 404


async def test_basemap_path_traversal_returns_400(client: AsyncClient, real_map_dataset_id: str):
    """パストラバーサル文字を含む location は 400 を返すこと（セキュリティ確認）。"""
    resp = await client.get(api_url("/api/v1/maps/../etc/basemap", real_map_dataset_id))
    # FastAPI のルーターが "/" を含む path パラメータをそのまま渡さないケースもあるが、
    # いずれにせよ 400 または 404 が返ること（200 は不可）
    assert resp.status_code in (400, 404, 422)


async def test_basemap_dotdot_returns_400(client: AsyncClient, real_map_dataset_id: str):
    """".." を含む location を指定したとき 400 が返ること。"""
    # FastAPI の URL ルーティングが %2F/%2E 等を受け入れる場合の確認
    resp = await client.get(api_url("/api/v1/maps/..%2Fetc%2Fpasswd/basemap", real_map_dataset_id))
    assert resp.status_code in (400, 404, 422)


# ── GET /api/v1/samples/{token}/sensor-data ───────────────────────────────────

async def test_sensor_data_returns_200(client: AsyncClient, real_keyframe_sample: tuple[str, str]):
    resp = await client.get(api_url(f"/api/v1/samples/{real_keyframe_sample[0]}/sensor-data", real_keyframe_sample[1]))
    assert resp.status_code == 200


async def test_sensor_data_is_dict(client: AsyncClient, real_keyframe_sample: tuple[str, str]):
    resp = await client.get(api_url(f"/api/v1/samples/{real_keyframe_sample[0]}/sensor-data", real_keyframe_sample[1]))
    assert isinstance(resp.json(), dict)


async def test_sensor_data_has_lidar_top_key(client: AsyncClient, real_keyframe_sample: tuple[str, str]):
    resp = await client.get(api_url(f"/api/v1/samples/{real_keyframe_sample[0]}/sensor-data", real_keyframe_sample[1]))
    assert "LIDAR_TOP" in resp.json(), f"LIDAR_TOP not in keys: {list(resp.json().keys())}"


async def test_sensor_data_has_cam_front_key(client: AsyncClient, real_keyframe_sample: tuple[str, str]):
    resp = await client.get(api_url(f"/api/v1/samples/{real_keyframe_sample[0]}/sensor-data", real_keyframe_sample[1]))
    assert "CAM_FRONT" in resp.json(), f"CAM_FRONT not in keys: {list(resp.json().keys())}"


async def test_sensor_data_values_have_required_fields(
    client: AsyncClient, real_keyframe_sample: tuple[str, str]
):
    resp = await client.get(api_url(f"/api/v1/samples/{real_keyframe_sample[0]}/sensor-data", real_keyframe_sample[1]))
    for channel, value in resp.json().items():
        assert "token" in value, f"token missing in {channel}"
        assert "filename" in value, f"filename missing in {channel}"
        assert "fileformat" in value, f"fileformat missing in {channel}"


async def test_sensor_data_lidar_fileformat(
    client: AsyncClient, real_keyframe_sample: tuple[str, str]
):
    """LIDAR_TOP の fileformat が "pcd" または "npz" であること。"""
    resp = await client.get(api_url(f"/api/v1/samples/{real_keyframe_sample[0]}/sensor-data", real_keyframe_sample[1]))
    lidar = resp.json().get("LIDAR_TOP")
    if lidar:
        assert lidar["fileformat"] in ("pcd", "npz"), \
            f"Unexpected fileformat: {lidar['fileformat']}"


async def test_sensor_data_no_ego_pose_key(
    client: AsyncClient, real_keyframe_sample: tuple[str, str]
):
    """EGO_POSE キーが含まれないこと（ego-pose は別エンドポイント担当）。"""
    resp = await client.get(api_url(f"/api/v1/samples/{real_keyframe_sample[0]}/sensor-data", real_keyframe_sample[1]))
    assert "EGO_POSE" not in resp.json()


async def test_sensor_data_not_found_returns_404(client: AsyncClient, real_dataset_id: str):
    resp = await client.get(
        api_url("/api/v1/samples/sample-does-not-exist-000/sensor-data", real_dataset_id)
    )
    assert resp.status_code == 404


# ── GET /api/v1/sensor-data/{token}/image ────────────────────────────────────

async def test_image_returns_200(client: AsyncClient, real_camera_sample_data: tuple[str, str]):
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_camera_sample_data[0]}/image", real_camera_sample_data[1]))
    assert resp.status_code == 200


async def test_image_content_type(client: AsyncClient, real_camera_sample_data: tuple[str, str]):
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_camera_sample_data[0]}/image", real_camera_sample_data[1]))
    ct = resp.headers["content-type"]
    assert ct.startswith("image/jpeg") or ct.startswith("image/png"), \
        f"Unexpected content-type: {ct}"


async def test_image_body_not_empty(client: AsyncClient, real_camera_sample_data: tuple[str, str]):
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_camera_sample_data[0]}/image", real_camera_sample_data[1]))
    assert len(resp.content) > 0


async def test_image_readable_by_pil(client: AsyncClient, real_camera_sample_data: tuple[str, str]):
    """PIL.Image.open で読み込めること（PIL が未インストールの場合はスキップ）。"""
    PIL = pytest.importorskip("PIL.Image")
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_camera_sample_data[0]}/image", real_camera_sample_data[1]))
    img = PIL.open(BytesIO(resp.content))
    assert img.width > 0
    assert img.height > 0


async def test_image_not_found_returns_404(client: AsyncClient, real_dataset_id: str):
    resp = await client.get(
        api_url("/api/v1/sensor-data/sd-does-not-exist-000/image", real_dataset_id)
    )
    assert resp.status_code == 404


async def test_image_lidar_token_returns_400(
    client: AsyncClient, real_lidar_sample_data: tuple[str, str]
):
    """LiDAR SampleData token を指定したとき 400 が返ること。"""
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_lidar_sample_data[0]}/image", real_lidar_sample_data[1]))
    assert resp.status_code == 400


# ── GET /api/v1/sensor-data/{token}/pointcloud ───────────────────────────────

async def test_pointcloud_returns_200(client: AsyncClient, real_lidar_sample_data: tuple[str, str]):
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_lidar_sample_data[0]}/pointcloud", real_lidar_sample_data[1]))
    assert resp.status_code == 200


async def test_pointcloud_has_required_keys(
    client: AsyncClient, real_lidar_sample_data: tuple[str, str]
):
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_lidar_sample_data[0]}/pointcloud", real_lidar_sample_data[1]))
    body = resp.json()
    assert "points" in body
    assert "num_points" in body


async def test_pointcloud_num_points_positive(
    client: AsyncClient, real_lidar_sample_data: tuple[str, str]
):
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_lidar_sample_data[0]}/pointcloud", real_lidar_sample_data[1]))
    assert resp.json()["num_points"] > 0


async def test_pointcloud_points_is_list(
    client: AsyncClient, real_lidar_sample_data: tuple[str, str]
):
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_lidar_sample_data[0]}/pointcloud", real_lidar_sample_data[1]))
    assert isinstance(resp.json()["points"], list)


async def test_pointcloud_each_point_has_xyzintensity(
    client: AsyncClient, real_lidar_sample_data: tuple[str, str]
):
    """各点が少なくとも x / y / z / intensity の 4 要素を持つこと。"""
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_lidar_sample_data[0]}/pointcloud", real_lidar_sample_data[1]))
    points = resp.json()["points"]
    assert len(points) > 0
    for pt in points[:10]:  # 先頭 10 点のみ確認（全件は遅い）
        assert len(pt) >= 4, f"Point should have >= 4 elements: {pt}"
        for v in pt:
            assert isinstance(v, (int, float)), f"Point value should be numeric: {v}"


async def test_pointcloud_count_matches_num_points(
    client: AsyncClient, real_lidar_sample_data: tuple[str, str]
):
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_lidar_sample_data[0]}/pointcloud", real_lidar_sample_data[1]))
    body = resp.json()
    assert len(body["points"]) == body["num_points"]


async def test_pointcloud_not_found_returns_404(client: AsyncClient, real_dataset_id: str):
    resp = await client.get(
        api_url("/api/v1/sensor-data/sd-does-not-exist-000/pointcloud", real_dataset_id)
    )
    assert resp.status_code == 404


async def test_pointcloud_image_token_returns_400(
    client: AsyncClient, real_camera_sample_data: tuple[str, str]
):
    """カメラ SampleData token を指定したとき 400 が返ること。"""
    resp = await client.get(api_url(f"/api/v1/sensor-data/{real_camera_sample_data[0]}/pointcloud", real_camera_sample_data[1]))
    assert resp.status_code == 400


# ── GET /api/v1/instances/{token}/annotations ────────────────────────────────

async def test_instance_annotations_returns_200(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    instance_token, _, dataset_id = real_instance_and_sample
    resp = await client.get(api_url(f"/api/v1/instances/{instance_token}/annotations", dataset_id))
    assert resp.status_code == 200


async def test_instance_annotations_is_list(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    instance_token, _, dataset_id = real_instance_and_sample
    resp = await client.get(api_url(f"/api/v1/instances/{instance_token}/annotations", dataset_id))
    assert isinstance(resp.json(), list)


async def test_instance_annotations_not_empty(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    instance_token, _, dataset_id = real_instance_and_sample
    resp = await client.get(api_url(f"/api/v1/instances/{instance_token}/annotations", dataset_id))
    assert len(resp.json()) >= 1


async def test_instance_annotations_has_required_fields(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    """AnnotationResponse + timestamp フィールドが存在すること。"""
    instance_token, _, dataset_id = real_instance_and_sample
    resp = await client.get(api_url(f"/api/v1/instances/{instance_token}/annotations", dataset_id))
    for item in resp.json():
        assert "token" in item
        assert "sample_token" in item
        assert "instance_token" in item
        assert "timestamp" in item
        assert "translation" in item
        assert "size" in item
        assert "rotation" in item
        assert "category_token" in item
        assert "attributes" in item


async def test_instance_annotations_ordered_by_timestamp(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    """timestamp が単調増加であること（2 件以上の場合）。"""
    instance_token, _, dataset_id = real_instance_and_sample
    resp = await client.get(api_url(f"/api/v1/instances/{instance_token}/annotations", dataset_id))
    timestamps = [item["timestamp"] for item in resp.json()]
    if len(timestamps) >= 2:
        assert timestamps == sorted(timestamps), \
            f"timestamps not in ascending order: {timestamps}"


async def test_instance_annotations_same_instance_token(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    """全 item の instance_token が要求した token と同一であること。"""
    instance_token, _, dataset_id = real_instance_and_sample
    resp = await client.get(api_url(f"/api/v1/instances/{instance_token}/annotations", dataset_id))
    for item in resp.json():
        assert item["instance_token"] == instance_token, \
            f"Unexpected instance_token: {item['instance_token']}"


async def test_instance_annotations_not_found_returns_404(
    client: AsyncClient, real_dataset_id: str
):
    """存在しない instance token → 404 が返ること。"""
    resp = await client.get(
        api_url("/api/v1/instances/inst-does-not-exist-000/annotations", real_dataset_id)
    )
    assert resp.status_code == 404


# ── GET /api/v1/instances/{token}/best-camera ────────────────────────────────

async def test_best_camera_returns_200(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    instance_token, sample_token, dataset_id = real_instance_and_sample
    resp = await client.get(
        api_url(
            f"/api/v1/instances/{instance_token}/best-camera?sample_token={sample_token}",
            dataset_id,
        )
    )
    assert resp.status_code == 200


async def test_best_camera_has_required_fields(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    instance_token, sample_token, dataset_id = real_instance_and_sample
    resp = await client.get(
        api_url(
            f"/api/v1/instances/{instance_token}/best-camera?sample_token={sample_token}",
            dataset_id,
        )
    )
    body = resp.json()
    assert "channel" in body
    assert "sample_data_token" in body


async def test_best_camera_channel_starts_with_cam(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    instance_token, sample_token, dataset_id = real_instance_and_sample
    resp = await client.get(
        api_url(
            f"/api/v1/instances/{instance_token}/best-camera?sample_token={sample_token}",
            dataset_id,
        )
    )
    assert resp.json()["channel"].startswith("CAM_"), \
        f"channel should start with CAM_: {resp.json()['channel']}"


async def test_best_camera_sample_data_token_exists(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    """返された sample_data_token が実際に存在する SampleData を指すこと。"""
    instance_token, sample_token, dataset_id = real_instance_and_sample
    resp = await client.get(
        api_url(
            f"/api/v1/instances/{instance_token}/best-camera?sample_token={sample_token}",
            dataset_id,
        )
    )
    sd_token = resp.json()["sample_data_token"]
    # sensor-data/{token}/image が 400（画像以外）または 200 であれば存在確認済み
    check = await client.get(api_url(f"/api/v1/sensor-data/{sd_token}/image", dataset_id))
    assert check.status_code != 404, \
        f"sample_data_token {sd_token!r} not found in DB"


@pytest.mark.skip(reason="実データ依存のため CI ではスキップ。ローカルの nuScenes DB で確認済み。")
async def test_best_camera_different_samples_return_results(client: AsyncClient):
    """複数の sample_token に対してそれぞれ 200 が返ること。

    instance_token が多数の annotation を持つことが確認済みのデータを使用。
    """
    for sample_token in _MULTI_ANN_SAMPLE_TOKENS:
        resp = await client.get(
            f"/api/v1/instances/{_MULTI_ANN_INSTANCE_TOKEN}/best-camera"
            f"?sample_token={sample_token}"
        )
        assert resp.status_code == 200, \
            f"Expected 200 for sample {sample_token}, got {resp.status_code}"
        assert "channel" in resp.json()


async def test_best_camera_not_found_instance_returns_404(
    client: AsyncClient, real_dataset_id: str
):
    """存在しない instance_token → 404 が返ること。"""
    resp = await client.get(api_url(
        "/api/v1/instances/inst-does-not-exist-000/best-camera"
        "?sample_token=sample-does-not-exist-000",
        real_dataset_id,
    ))
    assert resp.status_code == 404


async def test_best_camera_not_found_sample_returns_404(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    """存在しない sample_token → 404 が返ること。"""
    instance_token, _, dataset_id = real_instance_and_sample
    resp = await client.get(api_url(
        f"/api/v1/instances/{instance_token}/best-camera"
        f"?sample_token=sample-does-not-exist-000",
        dataset_id,
    ))
    assert resp.status_code == 404


async def test_best_camera_wrong_sample_returns_404(
    client: AsyncClient, real_instance_and_sample: tuple[str, str, str]
):
    """Instance と無関係の sample_token を渡したとき 404 が返ること。"""
    instance_token, _, dataset_id = real_instance_and_sample
    # lgcat fixture のサンプル（アノテーションなし）
    unrelated_sample = "sample-lgcat-001"
    resp = await client.get(api_url(
        f"/api/v1/instances/{instance_token}/best-camera"
        f"?sample_token={unrelated_sample}",
        dataset_id,
    ))
    assert resp.status_code == 404


# ── GET /api/v1/sensor-data/{token}/image?max_size=N ─────────────────────────

async def test_image_max_size_downscales(
    client: AsyncClient, real_camera_sample_data: tuple[str, str]
):
    """max_size 指定時に長辺が max_size 以下へ縮小されること。"""
    PIL = pytest.importorskip("PIL.Image")
    resp = await client.get(api_url(
        f"/api/v1/sensor-data/{real_camera_sample_data[0]}/image?max_size=320",
        real_camera_sample_data[1],
    ))
    assert resp.status_code == 200
    img = PIL.open(BytesIO(resp.content))
    assert max(img.width, img.height) <= 320


async def test_image_max_size_keeps_aspect_ratio(
    client: AsyncClient, real_camera_sample_data: tuple[str, str]
):
    """縮小時にアスペクト比が維持されること。"""
    PIL = pytest.importorskip("PIL.Image")
    orig = await client.get(api_url(f"/api/v1/sensor-data/{real_camera_sample_data[0]}/image", real_camera_sample_data[1]))
    small = await client.get(api_url(
        f"/api/v1/sensor-data/{real_camera_sample_data[0]}/image?max_size=320",
        real_camera_sample_data[1],
    ))
    orig_img = PIL.open(BytesIO(orig.content))
    small_img = PIL.open(BytesIO(small.content))
    orig_ratio = orig_img.width / orig_img.height
    small_ratio = small_img.width / small_img.height
    assert abs(orig_ratio - small_ratio) < 0.05


async def test_image_max_size_larger_than_original_returns_original(
    client: AsyncClient, real_camera_sample_data: tuple[str, str]
):
    """max_size が元サイズ以上なら元 bytes がそのまま返ること。"""
    orig = await client.get(api_url(f"/api/v1/sensor-data/{real_camera_sample_data[0]}/image", real_camera_sample_data[1]))
    same = await client.get(api_url(
        f"/api/v1/sensor-data/{real_camera_sample_data[0]}/image?max_size=4096",
        real_camera_sample_data[1],
    ))
    assert same.content == orig.content


async def test_image_max_size_out_of_range_returns_422(
    client: AsyncClient, real_camera_sample_data: tuple[str, str]
):
    for bad in (10, 8000):
        resp = await client.get(api_url(
            f"/api/v1/sensor-data/{real_camera_sample_data[0]}/image?max_size={bad}",
            real_camera_sample_data[1],
        ))
        assert resp.status_code == 422, f"max_size={bad} should be rejected"
