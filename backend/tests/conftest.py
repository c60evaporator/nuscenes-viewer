from pathlib import Path

import pytest
from geoalchemy2.shape import from_shape
from httpx import AsyncClient, ASGITransport
from shapely.geometry import LineString, MultiPolygon, Polygon
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.dependencies import get_db
from app.json_conversion.tokens import make_token_mapper
from app.lib.paths import resolve_data_path
from app.main import app
from app.models.annotation import Category, Instance, SampleAnnotation
from app.models.annotation_edit import AnnotationEdit
from app.models.dataset import Dataset
from app.models.map import DrivableArea, Lane, MapLine, MapMeta, MapPolygon, RoadDivider, RoadSegment
from app.models.map_set import MapSet
from app.models.scene import Log, Sample, Scene
from app.models.sensor import CalibratedSensor, EgoPose, SampleData, Sensor


# ── データセット / マップセット用定数 ─────────────────────────────────────────

# 実データと衝突しないテスト専用の UUID（dataset_id / map_set_id は UUID 文字列）
_TEST_DATASET_ID = "00000000-0000-4000-8000-0000000000ff"
_TEST_MAP_SET_ID = "00000000-0000-4000-8000-0000000000fe"
# マップ未紐付け（map_set_id が NULL）のデータセット
_NOMAP_DATASET_ID = "00000000-0000-4000-8000-0000000000fc"
# cross-dataset ガード検証用の 2 つ目のデータセット
_OTHER_DATASET_ID = "00000000-0000-4000-8000-0000000000fb"
# datasets.dataroot / map_sets.dataroot は NOT NULL（DATA_ROOT からの相対パス）。
# 実データを読むテストは real_* fixture が DB の実 dataroot を使うので、
# ここは「行を作るために必要な値」でしかない
_TEST_DATAROOT = "test-dataroot"
_OTHER_DATAROOT = "other-dataroot"


_API_PREFIX = "/api/v1"


def api_url(path: str, dataset_id: str = _TEST_DATASET_ID) -> str:
    """dataset スコープの API URL（/api/v1/datasets/{dataset_id}/...）を組み立てる。

    呼び出し側は素のパス（例: "/api/v1/scenes?limit=1"）を渡す。ここで
    /api/v1 の直後に /datasets/{dataset_id} を差し込むので、URL の階層化に
    追従するのはこの関数だけで済む。

    スコープ外の URL（/datasets, /map-sets）と、スコープの無い URL が
    到達不能であることを検証するテストは、このヘルパーを使わず生のパスを渡すこと。
    """
    assert path.startswith(_API_PREFIX), path
    return f"{_API_PREFIX}/datasets/{dataset_id}{path[len(_API_PREFIX):]}"

# POST /scenes/import に渡す token は source 空間。DB 上の sensors.token は
# 名前空間化後の値になるため、fixture でも同じ変換規則で作る。
_map_test_token = make_token_mapper(_TEST_DATASET_ID)
_SENSOR_SOURCE_TOKEN = "sensor-refdata-src-001"


# ── マップテスト用定数 ────────────────────────────────────────────────────────

# 実際の NuScenes データとの衝突を避けるため独自 location を使う
_MAP_LOCATION = "test-boston-seaport"
_MAP_META_TOKEN = "map-maptest-001"
_MAP_POLY1_TOKEN = "mpoly-maptest-001"   # Lane 用
_MAP_POLY2_TOKEN = "mpoly-maptest-002"   # RoadSegment 用
_MAP_LINE1_TOKEN = "mline-maptest-001"   # RoadDivider 用
_MAP_DA_TOKEN = "da-maptest-001"
_MAP_LANE_TOKEN = "lane-maptest-001"
_MAP_RS_TOKEN = "rs-maptest-001"
_MAP_RD_TOKEN = "rd-maptest-001"

# boston-seaport 付近の有効 WGS84 座標（lat 42.33-42.34, lon -71.01 to -71.00）
_POLY = Polygon([
    (-71.0100, 42.3350),
    (-71.0050, 42.3350),
    (-71.0050, 42.3400),
    (-71.0100, 42.3400),
    (-71.0100, 42.3350),
])
_MULTIPOLY_WKB = from_shape(MultiPolygon([_POLY]), srid=4326)
_POLY_WKB = from_shape(_POLY, srid=4326)
_LINE_WKB = from_shape(LineString([(-71.0100, 42.3360), (-71.0050, 42.3360)]), srid=4326)


# ── log_and_scene テスト用定数 ────────────────────────────────────────────────

_LGCAT_LOG_TOKEN     = "log-lgcat-001"
_LGCAT_SCENE_TOKEN   = "scene-lgcat-001"
_LGCAT_SENSOR_TOKEN  = "sensor-lgcat-001"
_LGCAT_CS_TOKEN      = "cs-lgcat-001"
_LGCAT_SAMPLE_TOKENS = ["sample-lgcat-001", "sample-lgcat-002", "sample-lgcat-003"]
_LGCAT_EP_TOKENS     = ["ep-lgcat-001",     "ep-lgcat-002",     "ep-lgcat-003"]
_LGCAT_SD_TOKENS     = ["sd-lgcat-001",     "sd-lgcat-002",     "sd-lgcat-003"]
_LGCAT_TIMESTAMPS    = [1_100_000, 2_200_000, 3_300_000]


# ── lidar_priority_scene テスト用定数 ─────────────────────────────────────────

_LPRI_LOG_TOKEN          = "log-lpri-001"
_LPRI_SCENE_TOKEN        = "scene-lpri-001"
_LPRI_SAMPLE_TOKEN       = "sample-lpri-001"
_LPRI_LIDAR_SENSOR_TOKEN = "sensor-lpri-lidar"
_LPRI_CAM_SENSOR_TOKEN   = "sensor-lpri-cam"
_LPRI_LIDAR_CS_TOKEN     = "cs-lpri-lidar"
_LPRI_CAM_CS_TOKEN       = "cs-lpri-cam"
_LPRI_LIDAR_EP_TOKEN     = "ep-lpri-lidar"
_LPRI_CAM_EP_TOKEN       = "ep-lpri-cam"
_LPRI_LIDAR_SD_TOKEN     = "sd-lpri-lidar"
_LPRI_CAM_SD_TOKEN       = "sd-lpri-cam"
_LPRI_TIMESTAMP          = 5_000_000
_LPRI_LIDAR_TRANSLATION  = [100.0, 0.0, 0.0]
_LPRI_CAM_TRANSLATION    = [0.0, 0.0, 0.0]


# ── アノテーションテスト用定数 ────────────────────────────────────────────────

_ANN_LOG_TOKEN = "log-anntest-001"
_ANN_SCENE_TOKEN = "scene-anntest-001"
_ANN_SAMPLE_TOKEN = "sample-anntest-001"
_ANN_CAT_TOKEN = "cat-anntest-001"
_ANN_INST_TOKEN = "inst-anntest-001"
_ANN_TOKEN_1 = "ann-anntest-001"
_ANN_TOKEN_2 = "ann-anntest-002"
_ANN_ADD_EDIT_TOKEN = "annedit-anntest-add-001"


def source_of(token: str) -> str:
    """fixture の source_token 命名規則（実データでは元 nuScenes の token）.

    エクスポートは既定で source_token を出力するため、fixture でも実データ同様に
    source_token を持たせる。テスト側は期待値をこの関数で組み立てる。
    """
    return f"src-{token}"

@pytest.fixture
async def db_session():
    """テスト用 AsyncSession。テスト終了後にロールバックして副作用を消す。

    NullPool を使うことで asyncpg の接続がイベントループに紐づく問題を回避する。
    各テストで独立した接続を作成し、テスト後にロールバックする。
    """
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            await conn.begin()
            session = AsyncSession(conn, expire_on_commit=False)
            try:
                yield session
            finally:
                await session.close()
                await conn.rollback()
    finally:
        await engine.dispose()


@pytest.fixture
async def client(db_session: AsyncSession, dataset: dict[str, str]):
    """dependency_override で db_session を注入した AsyncClient。

    読み取り API は dataset_id 必須（存在しない ID は 404）なので、
    api_url() の既定値 _TEST_DATASET_ID が常に解決できるよう dataset に依存する。
    """
    async def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as ac:
            yield ac
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
async def dataset(db_session: AsyncSession) -> dict[str, str]:
    """テスト用の MapSet / Dataset。

    dataset_id / map_set_id は NOT NULL（server_default なし）のため、
    行を作る全 fixture はこの fixture に依存して ID を受け取る。
    db_session のロールバックにより、テスト終了後に消える。
    """
    map_set = MapSet(
        id=_TEST_MAP_SET_ID,
        name="test-map-set",
        source="nuscenes",
        version="1.3",
        dataroot=_TEST_DATAROOT,
    )
    db_session.add(map_set)
    await db_session.flush()

    ds = Dataset(
        id=_TEST_DATASET_ID,
        name="test-dataset",
        dataset_type="nuscenes",
        version="v1.0-test",
        dataroot=_TEST_DATAROOT,
        map_set_id=_TEST_MAP_SET_ID,
    )
    db_session.add(ds)
    await db_session.flush()
    return {"dataset_id": ds.id, "map_set_id": map_set.id}


@pytest.fixture
async def dataset_without_map_set(db_session: AsyncSession) -> str:
    """map_set 未紐付けの Dataset（map_set_id が NULL）。ID を返す。"""
    ds = Dataset(
        id=_NOMAP_DATASET_ID,
        name="test-dataset-nomap",
        dataset_type="nuscenes",
        version="v1.0-test",
        dataroot=_TEST_DATAROOT,
        map_set_id=None,
    )
    db_session.add(ds)
    await db_session.flush()
    return ds.id


@pytest.fixture
async def other_dataset(db_session: AsyncSession, dataset: dict[str, str]) -> str:
    """cross-dataset ガード検証用の 2 つ目の Dataset（同じ map_set を参照）。ID を返す。"""
    ds = Dataset(
        id=_OTHER_DATASET_ID,
        name="test-dataset-other",
        dataset_type="nuscenes",
        version="v1.0-test",
        # 別ルートを指す（dataroot ごとにパス解決が分かれることの検証に使う）
        dataroot=_OTHER_DATAROOT,
        map_set_id=dataset["map_set_id"],
    )
    db_session.add(ds)
    await db_session.flush()
    return ds.id


@pytest.fixture
async def ref_data(db_session: AsyncSession, dataset: dict[str, str]) -> dict[str, str]:
    """scene import / delete テスト用の参照データ（location / sensor_token / category_token）。

    空 DB（CI: alembic upgrade head のみでデータ seed なし）でも自己完結するよう、
    MapMeta / Sensor / Category を独自トークンで seed してから返す。実データがある
    環境（ローカル）とも衝突しない固有値を使う。
    db_session のロールバックにより、テスト終了後に全レコードが消える。
    """
    meta = MapMeta(
        token="map-refdata-001",
        map_set_id=dataset["map_set_id"],
        location="test-refdata-seaport",
        version="1.3",
        canvas_edge=[2000.0, 2000.0],
    )
    sensor = Sensor(
        token=_map_test_token(_SENSOR_SOURCE_TOKEN),
        dataset_id=dataset["dataset_id"],
        source_token=_SENSOR_SOURCE_TOKEN,
        channel="CAM_FRONT",
        modality="camera",
    )
    category = Category(
        token="cat-refdata-001",
        dataset_id=dataset["dataset_id"],
        name="vehicle.car",
        description=None,
    )
    db_session.add_all([meta, sensor, category])
    await db_session.flush()
    return {
        "dataset_id": dataset["dataset_id"],
        "map_set_id": dataset["map_set_id"],
        "location": meta.location,
        # POST /scenes/import に渡すのは source 空間の token（DB には名前空間化して入る）
        "sensor_token": _SENSOR_SOURCE_TOKEN,
        "sensor_db_token": sensor.token,
        "category_token": category.token,
    }


@pytest.fixture
async def log_and_scene(db_session: AsyncSession, dataset: dict[str, str]) -> Scene:
    """テスト用の Log / Scene / Sample×3 / EgoPose×3 / SampleData×3。

    ego-poses エンドポイントと instances エンドポイントのテストで使用。
    EgoPose は _LGCAT_TIMESTAMPS 昇順で 3 件。
    SampleData は is_key_frame=True で各 Sample に 1 件ずつリンク。
    db_session のロールバックにより、テスト終了後に全レコードが消える。
    """
    log = Log(
        token=_LGCAT_LOG_TOKEN,
        dataset_id=dataset["dataset_id"],
        logfile="lgcat.log",
        vehicle="test-vehicle-lgcat",
        date_captured="2024-01-01",
        location="boston-seaport",
    )
    db_session.add(log)
    await db_session.flush()

    scene = Scene(
        token=_LGCAT_SCENE_TOKEN,
        dataset_id=dataset["dataset_id"],
        log_token=_LGCAT_LOG_TOKEN,
        name="scene-lgcat-alpha",
        description=None,
        nbr_samples=3,
        first_sample_token=_LGCAT_SAMPLE_TOKENS[0],
        last_sample_token=_LGCAT_SAMPLE_TOKENS[2],
    )
    db_session.add(scene)
    await db_session.flush()

    sensor = Sensor(
        token=_LGCAT_SENSOR_TOKEN,
        dataset_id=dataset["dataset_id"],
        channel="LIDAR_TOP",
        modality="lidar",
    )
    db_session.add(sensor)
    await db_session.flush()

    cs = CalibratedSensor(
        token=_LGCAT_CS_TOKEN,
        dataset_id=dataset["dataset_id"],
        sensor_token=_LGCAT_SENSOR_TOKEN,
        translation=[0.0, 0.0, 1.8],
        rotation=[1.0, 0.0, 0.0, 0.0],
        camera_intrinsic=None,
    )
    db_session.add(cs)
    await db_session.flush()

    for i in range(3):
        ep = EgoPose(
            token=_LGCAT_EP_TOKENS[i],
            dataset_id=dataset["dataset_id"],
            timestamp=_LGCAT_TIMESTAMPS[i],
            translation=[float(i), 0.0, 0.0],
            rotation=[1.0, 0.0, 0.0, 0.0],
        )
        db_session.add(ep)
    await db_session.flush()

    for i in range(3):
        sample = Sample(
            token=_LGCAT_SAMPLE_TOKENS[i],
            dataset_id=dataset["dataset_id"],
            scene_token=_LGCAT_SCENE_TOKEN,
            timestamp=_LGCAT_TIMESTAMPS[i],
            prev=None,
            next=None,
        )
        db_session.add(sample)
    await db_session.flush()

    for i in range(3):
        sd = SampleData(
            token=_LGCAT_SD_TOKENS[i],
            dataset_id=dataset["dataset_id"],
            sample_token=_LGCAT_SAMPLE_TOKENS[i],
            calibrated_sensor_token=_LGCAT_CS_TOKEN,
            ego_pose_token=_LGCAT_EP_TOKENS[i],
            filename="samples/LIDAR_TOP/test.pcd.bin",
            fileformat="pcd",
            timestamp=_LGCAT_TIMESTAMPS[i],
            is_key_frame=True,
            width=None,
            height=None,
            prev=None,
            next=None,
        )
        db_session.add(sd)
    await db_session.flush()

    return scene


@pytest.fixture
async def lidar_priority_scene(db_session: AsyncSession, dataset: dict[str, str]) -> Scene:
    """LIDAR_TOP優先ロジック検証用の Log / Scene / Sample×1 / Sensor×2 / CalibratedSensor×2 /
    EgoPose×2 / SampleData×2。

    1つの sample に対し、CAM_FRONT（timestamp が早い）と LIDAR_TOP（timestamp が遅い）の
    is_key_frame=True な SampleData を作成する。get_ego_poses_by_scene が timestamp に
    関わらず LIDAR_TOP の ego_pose を返すことを確認するために使う。
    db_session のロールバックにより、テスト終了後に全レコードが消える。
    """
    log = Log(
        token=_LPRI_LOG_TOKEN,
        dataset_id=dataset["dataset_id"],
        logfile="lpri.log",
        vehicle="test-vehicle-lpri",
        date_captured="2024-01-01",
        location="boston-seaport",
    )
    db_session.add(log)
    await db_session.flush()

    scene = Scene(
        token=_LPRI_SCENE_TOKEN,
        dataset_id=dataset["dataset_id"],
        log_token=_LPRI_LOG_TOKEN,
        name="scene-lpri-alpha",
        description=None,
        nbr_samples=1,
        first_sample_token=_LPRI_SAMPLE_TOKEN,
        last_sample_token=_LPRI_SAMPLE_TOKEN,
    )
    db_session.add(scene)
    await db_session.flush()

    lidar_sensor = Sensor(token=_LPRI_LIDAR_SENSOR_TOKEN, dataset_id=dataset["dataset_id"],
                          channel="LIDAR_TOP", modality="lidar")
    cam_sensor = Sensor(token=_LPRI_CAM_SENSOR_TOKEN, dataset_id=dataset["dataset_id"],
                        channel="CAM_FRONT", modality="camera")
    db_session.add_all([lidar_sensor, cam_sensor])
    await db_session.flush()

    lidar_cs = CalibratedSensor(
        token=_LPRI_LIDAR_CS_TOKEN,
        dataset_id=dataset["dataset_id"],
        sensor_token=_LPRI_LIDAR_SENSOR_TOKEN,
        translation=[0.0, 0.0, 1.8],
        rotation=[1.0, 0.0, 0.0, 0.0],
        camera_intrinsic=None,
    )
    cam_cs = CalibratedSensor(
        token=_LPRI_CAM_CS_TOKEN,
        dataset_id=dataset["dataset_id"],
        sensor_token=_LPRI_CAM_SENSOR_TOKEN,
        translation=[0.0, 0.0, 1.5],
        rotation=[1.0, 0.0, 0.0, 0.0],
        camera_intrinsic=None,
    )
    db_session.add_all([lidar_cs, cam_cs])
    await db_session.flush()

    # CAM_FRONT: timestamp が早い（従来ロジックではこちらが選ばれてしまう）
    cam_ep = EgoPose(
        token=_LPRI_CAM_EP_TOKEN,
        dataset_id=dataset["dataset_id"],
        timestamp=_LPRI_TIMESTAMP,
        translation=_LPRI_CAM_TRANSLATION,
        rotation=[1.0, 0.0, 0.0, 0.0],
    )
    # LIDAR_TOP: timestamp が遅い
    lidar_ep = EgoPose(
        token=_LPRI_LIDAR_EP_TOKEN,
        dataset_id=dataset["dataset_id"],
        timestamp=_LPRI_TIMESTAMP + 100,
        translation=_LPRI_LIDAR_TRANSLATION,
        rotation=[1.0, 0.0, 0.0, 0.0],
    )
    db_session.add_all([cam_ep, lidar_ep])
    await db_session.flush()

    sample = Sample(
        token=_LPRI_SAMPLE_TOKEN,
        dataset_id=dataset["dataset_id"],
        scene_token=_LPRI_SCENE_TOKEN,
        timestamp=_LPRI_TIMESTAMP,
        prev=None,
        next=None,
    )
    db_session.add(sample)
    await db_session.flush()

    cam_sd = SampleData(
        token=_LPRI_CAM_SD_TOKEN,
        dataset_id=dataset["dataset_id"],
        sample_token=_LPRI_SAMPLE_TOKEN,
        calibrated_sensor_token=_LPRI_CAM_CS_TOKEN,
        ego_pose_token=_LPRI_CAM_EP_TOKEN,
        filename="samples/CAM_FRONT/test.jpg",
        fileformat="jpg",
        timestamp=_LPRI_TIMESTAMP,
        is_key_frame=True,
        width=1600,
        height=900,
        prev=None,
        next=None,
    )
    lidar_sd = SampleData(
        token=_LPRI_LIDAR_SD_TOKEN,
        dataset_id=dataset["dataset_id"],
        sample_token=_LPRI_SAMPLE_TOKEN,
        calibrated_sensor_token=_LPRI_LIDAR_CS_TOKEN,
        ego_pose_token=_LPRI_LIDAR_EP_TOKEN,
        filename="samples/LIDAR_TOP/test.pcd.bin",
        fileformat="pcd",
        timestamp=_LPRI_TIMESTAMP + 100,
        is_key_frame=True,
        width=None,
        height=None,
        prev=None,
        next=None,
    )
    db_session.add_all([cam_sd, lidar_sd])
    await db_session.flush()

    return scene


# 実データ由来の fixture は token と一緒に **その行の dataset_id** を返す。
# 読み取り API が dataset スコープ化されたため、固定の _TEST_DATASET_ID では 404 になる。

@pytest.fixture
async def real_dataset_id(db_session: AsyncSession) -> str:
    """実 NuScenes データ（アノテーション付き）を持つデータセットの ID を返す。

    データが無い環境（CI: alembic upgrade head のみ）では pytest.skip する。
    """
    result = await db_session.execute(select(SampleAnnotation.dataset_id).limit(1))
    dataset_id = result.scalar_one_or_none()
    if dataset_id is None:
        pytest.skip("No SampleAnnotation in DB")
    return dataset_id

async def _real_file_path(db_session: AsyncSession, sd: SampleData) -> Path:
    """実データの絶対パスを返す（sd が属する dataset の dataroot 起点）.

    sample_data.filename は dataset ルートからの相対パスなので、
    DATA_ROOT だけでは解決できず dataset.dataroot と組で解く必要がある。
    """
    dataroot = await db_session.scalar(
        select(Dataset.dataroot).where(Dataset.id == sd.dataset_id)
    )
    return resolve_data_path(dataroot, sd.filename)


@pytest.fixture
async def real_lidar_sample_data(db_session: AsyncSession) -> tuple[str, str]:
    """実際の .pcd.bin がある LIDAR_TOP SampleData の (token, dataset_id) を返す。

    ファイルが存在しない環境では pytest.skip() でスキップする。
    """
    result = await db_session.execute(
        select(SampleData)
        .join(CalibratedSensor, SampleData.calibrated_sensor_token == CalibratedSensor.token)
        .join(Sensor, CalibratedSensor.sensor_token == Sensor.token)
        .where(
            Sensor.modality == "lidar",
            SampleData.is_key_frame.is_(True),
        )
        .limit(1)
    )
    sd = result.scalar_one_or_none()
    if sd is None:
        pytest.skip("No LiDAR SampleData in DB")
    path = await _real_file_path(db_session, sd)
    if not path.exists():
        pytest.skip(f"LiDAR file not found: {path}")
    return sd.token, sd.dataset_id


@pytest.fixture
async def real_camera_sample_data(db_session: AsyncSession) -> tuple[str, str]:
    """実際の jpg がある CAM_FRONT SampleData の (token, dataset_id) を返す。

    ファイルが存在しない環境では pytest.skip() でスキップする。
    """
    result = await db_session.execute(
        select(SampleData)
        .join(CalibratedSensor, SampleData.calibrated_sensor_token == CalibratedSensor.token)
        .join(Sensor, CalibratedSensor.sensor_token == Sensor.token)
        .where(
            Sensor.modality == "camera",
            Sensor.channel == "CAM_FRONT",
            SampleData.is_key_frame.is_(True),
        )
        .limit(1)
    )
    sd = result.scalar_one_or_none()
    if sd is None:
        pytest.skip("No CAM_FRONT SampleData in DB")
    path = await _real_file_path(db_session, sd)
    if not path.exists():
        pytest.skip(f"Camera file not found: {path}")
    return sd.token, sd.dataset_id


@pytest.fixture
async def real_keyframe_sample(db_session: AsyncSession) -> tuple[str, str]:
    """カメラ is_key_frame SampleData を持つ Sample の (token, dataset_id) を返す。

    sensor-data エンドポイントのテストで使用。
    """
    result = await db_session.execute(
        select(SampleData.sample_token, SampleData.dataset_id)
        .join(CalibratedSensor, SampleData.calibrated_sensor_token == CalibratedSensor.token)
        .join(Sensor, CalibratedSensor.sensor_token == Sensor.token)
        .where(
            Sensor.modality == "camera",
            SampleData.is_key_frame.is_(True),
        )
        .limit(1)
    )
    row = result.first()
    if row is None:
        pytest.skip("No key frame sample with camera SampleData in DB")
    return row[0], row[1]


@pytest.fixture
async def real_instance_and_sample(db_session: AsyncSession) -> tuple[str, str, str]:
    """DB から 1 件の SampleAnnotation を選び (instance_token, sample_token, dataset_id) を返す。"""
    result = await db_session.execute(select(SampleAnnotation).limit(1))
    ann = result.scalar_one_or_none()
    if ann is None:
        pytest.skip("No SampleAnnotation in DB")
    return ann.instance_token, ann.sample_token, ann.dataset_id


@pytest.fixture
async def real_instance_data(db_session: AsyncSession) -> tuple[str, str, str]:
    """DB から 1 件の SampleAnnotation を選び (instance_token, scene_token, dataset_id) を返す。

    GET /instances と GET /instances/{token} のフィルタテストで使用。
    """
    result = await db_session.execute(select(SampleAnnotation).limit(1))
    ann = result.scalar_one_or_none()
    if ann is None:
        pytest.skip("No SampleAnnotation in DB")
    sample_result = await db_session.execute(
        select(Sample).where(Sample.token == ann.sample_token)
    )
    sample = sample_result.scalar_one_or_none()
    if sample is None:
        pytest.skip("No Sample found for the annotation")
    return ann.instance_token, sample.scene_token, ann.dataset_id


@pytest.fixture
async def sample_annotation(db_session: AsyncSession, dataset: dict[str, str]) -> SampleAnnotation:
    """テスト用の最小限のアノテーションレコード。

    依存するレコード（Log / Scene / Sample / Category / Instance）も合わせて作成する。
    実際の NuScenes データには依存しない（ユニークなトークンを使用）。
    db_session のロールバックにより、テスト終了後に全レコードが消える。
    """
    log = Log(
        token=_ANN_LOG_TOKEN,
        source_token=source_of(_ANN_LOG_TOKEN),
        dataset_id=dataset["dataset_id"],
        logfile="anntest.log",
        vehicle="test-vehicle-ann",
        date_captured="2024-01-01",
        location="boston-seaport",
    )
    db_session.add(log)
    await db_session.flush()

    scene = Scene(
        token=_ANN_SCENE_TOKEN,
        source_token=source_of(_ANN_SCENE_TOKEN),
        dataset_id=dataset["dataset_id"],
        log_token=_ANN_LOG_TOKEN,
        name="scene-anntest-alpha",
        description=None,
        nbr_samples=1,
        first_sample_token=_ANN_SAMPLE_TOKEN,
        last_sample_token=_ANN_SAMPLE_TOKEN,
    )
    db_session.add(scene)
    await db_session.flush()

    sample = Sample(
        token=_ANN_SAMPLE_TOKEN,
        source_token=source_of(_ANN_SAMPLE_TOKEN),
        dataset_id=dataset["dataset_id"],
        scene_token=_ANN_SCENE_TOKEN,
        timestamp=1_000_000,
        prev=None,
        next=None,
    )
    db_session.add(sample)
    await db_session.flush()

    category = Category(
        token=_ANN_CAT_TOKEN,
        source_token=source_of(_ANN_CAT_TOKEN),
        dataset_id=dataset["dataset_id"],
        name="vehicle.car",
        description=None,
    )
    db_session.add(category)
    await db_session.flush()

    # Instance.first/last_annotation_token は循環FK → None のまま
    instance = Instance(
        token=_ANN_INST_TOKEN,
        source_token=source_of(_ANN_INST_TOKEN),
        dataset_id=dataset["dataset_id"],
        category_token=_ANN_CAT_TOKEN,
        nbr_annotations=1,
        first_annotation_token=None,
        last_annotation_token=None,
    )
    db_session.add(instance)
    await db_session.flush()

    # SampleAnnotationは2件作る（test_list_annotations_offset_shifts_results用）。prev/next は None のまま。
    annotation1 = SampleAnnotation(
        token=_ANN_TOKEN_1,
        source_token=source_of(_ANN_TOKEN_1),
        dataset_id=dataset["dataset_id"],
        sample_token=_ANN_SAMPLE_TOKEN,
        instance_token=_ANN_INST_TOKEN,
        translation=[1.0, 2.0, 3.0],
        rotation=[1.0, 0.0, 0.0, 0.0],
        size=[2.0, 4.0, 1.5],
        prev=None,
        next=None,
        num_lidar_pts=10,
        num_radar_pts=0,
        visibility_token=None,
    )
    annotation2 = SampleAnnotation(
        token=_ANN_TOKEN_2,
        source_token=source_of(_ANN_TOKEN_2),
        dataset_id=dataset["dataset_id"],
        sample_token=_ANN_SAMPLE_TOKEN,
        instance_token=_ANN_INST_TOKEN,
        translation=[4.0, 5.0, 6.0],
        rotation=[1.0, 0.0, 0.0, 0.0],
        size=[1.0, 2.0, 1.0],
        prev=None,
        next=None,
        num_lidar_pts=5,
        num_radar_pts=0,
        visibility_token=None,
    )
    db_session.add(annotation1)
    db_session.add(annotation2)
    await db_session.flush()

    return annotation1  # どちらか一方を返せば十分なので annotation1 を返す


@pytest.fixture
async def annotation_edit_add(
    db_session: AsyncSession, sample_annotation: SampleAnnotation, dataset: dict[str, str]
) -> AnnotationEdit:
    """edit_type='add' の AnnotationEdit を1件作成する。

    get_all() のページング (limit) が add edit を含めても超過しないことを
    検証する回帰テストで使用する。db_session のロールバックにより、テスト終了後に消える。
    """
    edit = AnnotationEdit(
        token=_ANN_ADD_EDIT_TOKEN,
        dataset_id=dataset["dataset_id"],
        base_token=None,
        edit_type="add",
        sample_token=_ANN_SAMPLE_TOKEN,
        instance_token=_ANN_INST_TOKEN,
        translation=[7.0, 8.0, 9.0],
        rotation=[1.0, 0.0, 0.0, 0.0],
        size=[2.0, 4.0, 1.5],
        prev=None,
        next=None,
        visibility_token=None,
        attribute_tokens=None,
        version=1,
    )
    db_session.add(edit)
    await db_session.flush()
    return edit


@pytest.fixture
async def map_meta(db_session: AsyncSession, dataset: dict[str, str]) -> MapMeta:
    """テスト用の最小限のマップレコード群。

    location="test-boston-seaport"（独自値）を使い実際の NuScenes データと隔離する。
    座標は boston-seaport 付近の有効 WGS84 範囲。
    依存チェーン:
        MapPolygon_1 ← Lane.polygon_token
        MapPolygon_2 ← RoadSegment.polygon_token
        MapLine_1    ← RoadDivider.line_token
        RoadSegment  ← RoadDivider.road_segment_token
        MapMeta / DrivableArea / Lane / RoadDivider はすべて同 location
    db_session のロールバックにより、テスト終了後に全レコードが消える。
    """
    # MapPolygon × 2（Lane / RoadSegment が参照する）
    poly1 = MapPolygon(token=_MAP_POLY1_TOKEN, map_set_id=dataset["map_set_id"],
                       location=_MAP_LOCATION, geom=_MULTIPOLY_WKB)
    poly2 = MapPolygon(token=_MAP_POLY2_TOKEN, map_set_id=dataset["map_set_id"],
                       location=_MAP_LOCATION, geom=_MULTIPOLY_WKB)
    db_session.add_all([poly1, poly2])
    await db_session.flush()

    # MapLine × 1（RoadDivider が参照する）
    line1 = MapLine(token=_MAP_LINE1_TOKEN, map_set_id=dataset["map_set_id"],
                    location=_MAP_LOCATION, geom=_LINE_WKB)
    db_session.add(line1)
    await db_session.flush()

    # MapMeta × 1
    meta = MapMeta(
        token=_MAP_META_TOKEN,
        map_set_id=dataset["map_set_id"],
        location=_MAP_LOCATION,
        version="1.3",
        canvas_edge=[2000.0, 2000.0],
    )
    db_session.add(meta)
    await db_session.flush()

    # DrivableArea × 1（MULTIPOLYGON geom）
    da = DrivableArea(
        token=_MAP_DA_TOKEN,
        map_set_id=dataset["map_set_id"],
        location=_MAP_LOCATION,
        geom=_MULTIPOLY_WKB,
        polygon_tokens=[_MAP_POLY1_TOKEN],
    )
    db_session.add(da)
    await db_session.flush()

    # Lane × 1（POLYGON geom, polygon_token FK）
    lane = Lane(
        token=_MAP_LANE_TOKEN,
        map_set_id=dataset["map_set_id"],
        location=_MAP_LOCATION,
        polygon_token=_MAP_POLY1_TOKEN,
        lane_type="CAR",
        from_edge_line_token=None,
        to_edge_line_token=None,
        left_lane_divider_segments=[],
        right_lane_divider_segments=[],
        arcline_path=[],
        incoming_tokens=[],
        outgoing_tokens=[],
        geom=_POLY_WKB,
    )
    db_session.add(lane)
    await db_session.flush()

    # RoadSegment × 1（POLYGON geom、RoadDivider が参照する）
    rs = RoadSegment(
        token=_MAP_RS_TOKEN,
        map_set_id=dataset["map_set_id"],
        location=_MAP_LOCATION,
        polygon_token=_MAP_POLY2_TOKEN,
        is_intersection=False,
        drivable_area_token=None,
        geom=_POLY_WKB,
    )
    db_session.add(rs)
    await db_session.flush()

    # RoadDivider × 1（LINESTRING geom）
    rd = RoadDivider(
        token=_MAP_RD_TOKEN,
        map_set_id=dataset["map_set_id"],
        location=_MAP_LOCATION,
        line_token=_MAP_LINE1_TOKEN,
        road_segment_token=_MAP_RS_TOKEN,
        geom=_LINE_WKB,
    )
    db_session.add(rd)
    await db_session.flush()

    return meta
