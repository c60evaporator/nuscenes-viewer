"""複数データセットルート（datasets.dataroot / map_sets.dataroot）の解決テスト.

nuScenes の filename は 'samples/CAM_FRONT/xxx.jpg' のようにデータセット内で
閉じた相対パスなので、**別データセットでも同じ値になりうる**。dataroot を
起点にしなければ取り違えが起きる、という点をここで固定する。
"""
import io
import uuid

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints import maps as maps_endpoint
from app.core.config import settings
from app.models.dataset import Dataset
from app.models.map import MapMeta
from app.models.map_set import MapSet
from app.models.scene import Log, Sample, Scene
from app.models.sensor import CalibratedSensor, EgoPose, SampleData, Sensor
from tests.conftest import api_url

pytestmark = pytest.mark.asyncio

# 2 つのデータセットが**同じ相対パス**を持つことがこのテストの肝
_SHARED_FILENAME = "samples/CAM_FRONT/shared-name.jpg"
_SHARED_BASEMAP = "maps/36092f0b03a857c6a3403e25b4b7aab3.png"
_LOCATION = "multi-root-location"


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, format="PNG")
    return buf.getvalue()


async def _make_dataset_with_image(
    db: AsyncSession, dataroot: str, image_bytes: bytes, data_root_dir
) -> tuple[str, str]:
    """dataroot 配下に画像を置き、それを指す dataset / sample_data を作る."""
    path = data_root_dir / dataroot / "samples" / "CAM_FRONT"
    path.mkdir(parents=True, exist_ok=True)
    (path / "shared-name.jpg").write_bytes(image_bytes)

    suffix = uuid.uuid4().hex[:8]
    ds = Dataset(
        id=str(uuid.uuid4()),
        name=f"multiroot-{suffix}",
        dataset_type="nuscenes",
        version="v1.0-test",
        dataroot=dataroot,
        map_set_id=None,
    )
    db.add(ds)
    await db.flush()

    log = Log(token=str(uuid.uuid4()), dataset_id=ds.id, logfile="x.log",
              vehicle="v", date_captured="2024-01-01", location=_LOCATION)
    db.add(log)
    await db.flush()

    # scenes.first/last_sample_token は NOT NULL なので、sample の token を先に決める
    sample_token = str(uuid.uuid4())
    scene = Scene(token=str(uuid.uuid4()), dataset_id=ds.id, log_token=log.token,
                  name=f"scene-{suffix}", description=None, nbr_samples=1,
                  first_sample_token=sample_token, last_sample_token=sample_token)
    db.add(scene)
    await db.flush()

    sensor = Sensor(token=str(uuid.uuid4()), dataset_id=ds.id,
                    channel="CAM_FRONT", modality="camera")
    db.add(sensor)
    await db.flush()

    cs = CalibratedSensor(token=str(uuid.uuid4()), dataset_id=ds.id,
                          sensor_token=sensor.token, translation=[0.0, 0.0, 0.0],
                          rotation=[1.0, 0.0, 0.0, 0.0], camera_intrinsic=None)
    ep = EgoPose(token=str(uuid.uuid4()), dataset_id=ds.id, timestamp=1,
                 translation=[0.0, 0.0, 0.0], rotation=[1.0, 0.0, 0.0, 0.0])
    db.add_all([cs, ep])
    await db.flush()

    sample = Sample(token=sample_token, dataset_id=ds.id,
                    scene_token=scene.token, timestamp=1, prev=None, next=None)
    db.add(sample)
    await db.flush()

    sd = SampleData(
        token=str(uuid.uuid4()), dataset_id=ds.id, sample_token=sample.token,
        calibrated_sensor_token=cs.token, ego_pose_token=ep.token,
        filename=_SHARED_FILENAME, fileformat="jpg", timestamp=1,
        is_key_frame=True, width=8, height=8, prev=None, next=None,
    )
    db.add(sd)
    await db.flush()
    return ds.id, sd.token


class TestSensorImageAcrossDataroots:
    async def test_same_filename_in_two_dataroots_serves_different_files(
        self, client: AsyncClient, db_session: AsyncSession, tmp_path, monkeypatch
    ):
        """dataroot が違えば、同じ filename でも別ファイルが配信されること."""
        monkeypatch.setattr(settings, "DATA_ROOT", str(tmp_path))
        red, blue = _png_bytes((255, 0, 0)), _png_bytes((0, 0, 255))

        ds_a, sd_a = await _make_dataset_with_image(db_session, "root-a", red, tmp_path)
        ds_b, sd_b = await _make_dataset_with_image(db_session, "root-b", blue, tmp_path)

        resp_a = await client.get(api_url(f"/api/v1/sensor-data/{sd_a}/image", ds_a))
        resp_b = await client.get(api_url(f"/api/v1/sensor-data/{sd_b}/image", ds_b))

        assert resp_a.status_code == 200
        assert resp_b.status_code == 200
        assert resp_a.content == red
        assert resp_b.content == blue
        assert resp_a.content != resp_b.content

    async def test_missing_file_in_own_dataroot_returns_404(
        self, client: AsyncClient, db_session: AsyncSession, tmp_path, monkeypatch
    ):
        """他ルートに同名ファイルがあっても、自分のルートに無ければ 404 になること."""
        monkeypatch.setattr(settings, "DATA_ROOT", str(tmp_path))
        await _make_dataset_with_image(db_session, "root-a", _png_bytes((255, 0, 0)), tmp_path)

        # root-b 側は DB だけ作ってファイルは置かない
        ds_b, sd_b = await _make_dataset_with_image(
            db_session, "root-b", _png_bytes((0, 0, 255)), tmp_path
        )
        (tmp_path / "root-b" / "samples" / "CAM_FRONT" / "shared-name.jpg").unlink()

        resp = await client.get(api_url(f"/api/v1/sensor-data/{sd_b}/image", ds_b))
        assert resp.status_code == 404


class TestBasemapCacheAcrossDataroots:
    """basemap のキャッシュキーに dataroot が入っていることの回帰テスト.

    nuScenes 標準の basemap はハッシュ名なので、別ルートに置いた別の map_set でも
    basemap_path が完全に同じ文字列になる。キャッシュキーがパスだけだと、
    先にアクセスした側の画像がもう片方にも返ってしまう。
    """

    @pytest.fixture(autouse=True)
    def _clear_cache(self):
        maps_endpoint._basemap_cache.clear()
        yield
        maps_endpoint._basemap_cache.clear()

    async def _make_map_set_dataset(
        self, db: AsyncSession, dataroot: str, png: bytes, data_root_dir
    ) -> str:
        maps_dir = data_root_dir / dataroot / "maps"
        maps_dir.mkdir(parents=True, exist_ok=True)
        (maps_dir / "36092f0b03a857c6a3403e25b4b7aab3.png").write_bytes(png)

        suffix = uuid.uuid4().hex[:8]
        ms = MapSet(id=str(uuid.uuid4()), name=f"ms-{suffix}", source="nuscenes",
                    version="1.3", dataroot=dataroot)
        db.add(ms)
        await db.flush()

        db.add(MapMeta(token=str(uuid.uuid4()), map_set_id=ms.id, source_token=None,
                       location=_LOCATION, version="1.3", canvas_edge=[100.0, 100.0],
                       basemap_path=_SHARED_BASEMAP))
        ds = Dataset(id=str(uuid.uuid4()), name=f"ds-{suffix}", dataset_type="nuscenes",
                     version="v1.0-test", dataroot=dataroot, map_set_id=ms.id)
        db.add(ds)
        await db.flush()
        return ds.id

    async def test_same_basemap_path_in_two_map_sets_serves_different_images(
        self, client: AsyncClient, db_session: AsyncSession, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(settings, "DATA_ROOT", str(tmp_path))
        red, blue = _png_bytes((255, 0, 0)), _png_bytes((0, 0, 255))

        ds_a = await self._make_map_set_dataset(db_session, "map-root-a", red, tmp_path)
        ds_b = await self._make_map_set_dataset(db_session, "map-root-b", blue, tmp_path)

        resp_a = await client.get(api_url(f"/api/v1/maps/{_LOCATION}/basemap", ds_a))
        resp_b = await client.get(api_url(f"/api/v1/maps/{_LOCATION}/basemap", ds_b))

        assert resp_a.status_code == 200
        assert resp_b.status_code == 200
        # 再エンコードされるのでバイト列は元と一致しないが、色は保たれる
        assert Image.open(io.BytesIO(resp_a.content)).convert("RGB").getpixel((0, 0)) == (255, 0, 0)
        assert Image.open(io.BytesIO(resp_b.content)).convert("RGB").getpixel((0, 0)) == (0, 0, 255)
