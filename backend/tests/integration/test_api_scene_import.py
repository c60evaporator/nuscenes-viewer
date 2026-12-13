"""POST /api/v1/scenes/import の統合テスト.

conftest の client / db_session を利用する。エンドポイント内の commit は
外側トランザクションの rollback（fixture teardown）で巻き戻される。

アップロードする JSON の token は「元データセットの token（source 空間）」であり、
DB には uuid5(dataset_id, 元token) に変換されて入る。DB 上の token を参照する
アサーションでは _db_token() で変換する。
"""
import json

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.json_conversion.tokens import make_token_mapper
from app.models.dataset import Dataset
from app.models.map import MapMeta
from app.models.sensor import Sensor
from tests.conftest import api_url

_P = "test-scnimp"   # 既存 DB の 32-hex token と衝突しない prefix


def _db_token(dataset_id: str, source_token: str) -> str:
    """アップロード token（source 空間）→ DB 上の token."""
    return make_token_mapper(dataset_id)(source_token)


async def _post_import(
    client: AsyncClient, payload: dict, dataset_id: str, *, dry_run: str = "false"
):
    # 投入先は URL の /datasets/{dataset_id} で決まる（Form には入れない）
    return await client.post(
        api_url("/api/v1/scenes/import", dataset_id),
        files=_to_files(payload),
        data={"dry_run": dry_run},
    )


def _make_payload(location: str, sensor_token: str, suffix: str = "a") -> dict[str, list[dict]]:
    """1 scene / 2 samples / 2 sample_data / 2 ego_pose / 1 log / 1 cs の最小ペイロード."""
    log_t    = f"{_P}-log-{suffix}"
    scene_t  = f"{_P}-scene-{suffix}"
    sample1  = f"{_P}-sample-{suffix}1"
    sample2  = f"{_P}-sample-{suffix}2"
    ep1      = f"{_P}-ep-{suffix}1"
    ep2      = f"{_P}-ep-{suffix}2"
    cs_t     = f"{_P}-cs-{suffix}"
    sd1      = f"{_P}-sd-{suffix}1"
    sd2      = f"{_P}-sd-{suffix}2"

    return {
        "scene.json": [{
            "token": scene_t, "log_token": log_t, "nbr_samples": 2,
            "first_sample_token": sample1, "last_sample_token": sample2,
            "name": "scene-import-test", "description": "test scene",
        }],
        "sample.json": [
            {"token": sample1, "timestamp": 1_000_000, "prev": "", "next": sample2, "scene_token": scene_t},
            {"token": sample2, "timestamp": 1_500_000, "prev": sample1, "next": "", "scene_token": scene_t},
        ],
        "sample_data.json": [
            {"token": sd1, "sample_token": sample1, "ego_pose_token": ep1,
             "calibrated_sensor_token": cs_t, "timestamp": 1_000_000, "fileformat": "jpg",
             "is_key_frame": True, "height": 900, "width": 1600,
             "filename": "samples/CAM_FRONT/test1.jpg", "prev": "", "next": sd2},
            {"token": sd2, "sample_token": sample2, "ego_pose_token": ep2,
             "calibrated_sensor_token": cs_t, "timestamp": 1_500_000, "fileformat": "jpg",
             "is_key_frame": True, "height": 900, "width": 1600,
             "filename": "samples/CAM_FRONT/test2.jpg", "prev": sd1, "next": ""},
        ],
        "ego_pose.json": [
            {"token": ep1, "timestamp": 1_000_000, "translation": [0, 0, 0], "rotation": [1, 0, 0, 0]},
            {"token": ep2, "timestamp": 1_500_000, "translation": [1, 1, 0], "rotation": [1, 0, 0, 0]},
        ],
        "log.json": [{
            "token": log_t, "logfile": "test-log", "vehicle": "test-vehicle",
            "date_captured": "2026-01-01", "location": location,
        }],
        "calibrated_sensor.json": [{
            "token": cs_t, "sensor_token": sensor_token,
            "translation": [0, 0, 0], "rotation": [1, 0, 0, 0],
            "camera_intrinsic": [[1000, 0, 800], [0, 1000, 450], [0, 0, 1]],
        }],
    }


def _to_files(payload: dict[str, list[dict]]) -> dict[str, tuple[str, bytes, str]]:
    key_map = {
        "scene.json":             "scenes_file",
        "sample.json":            "samples_file",
        "sample_data.json":       "sample_data_file",
        "ego_pose.json":          "ego_pose_file",
        "log.json":               "log_file",
        "calibrated_sensor.json": "calibrated_sensor_file",
    }
    return {
        key_map[name]: (name, json.dumps(rows).encode(), "application/json")
        for name, rows in payload.items()
    }


class TestSceneImportSuccess:
    async def test_import_success(self, client: AsyncClient, ref_data: dict[str, str]):
        payload = _make_payload(ref_data["location"], ref_data["sensor_token"])
        res = await _post_import(client, payload, ref_data["dataset_id"])
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["ok"] is True
        assert body["dry_run"] is False
        assert body["imported_counts"] == {
            "scenes": 1, "samples": 2, "sample_data": 2,
            "ego_pose": 2, "log": 1, "calibrated_sensor": 1,
        }
        assert body["added_scene_names"] == ["scene-import-test"]
        assert body["errors"] == []

        # scene が is_user_created=true で登録されていること（token は名前空間化済み）
        scene_token = _db_token(ref_data["dataset_id"], payload["scene.json"][0]["token"])
        res2 = await client.get(api_url(f"/api/v1/scenes/{scene_token}", ref_data["dataset_id"]))
        assert res2.status_code == 200
        assert res2.json()["is_user_created"] is True

        # samples の prev/next チェーンが補完されていること
        res3 = await client.get(
            api_url(f"/api/v1/scenes/{scene_token}/samples", ref_data["dataset_id"])
        )
        samples = sorted(res3.json(), key=lambda s: s["timestamp"])
        assert len(samples) == 2
        assert samples[0]["next"] == samples[1]["token"]
        assert samples[1]["prev"] == samples[0]["token"]

    async def test_import_dedups_existing_calibrated_sensor(
        self, client: AsyncClient, ref_data: dict[str, str],
    ):
        """既存 DB の calibrated_sensor token を再送してもスキップされ 0 件になる.

        1 回目のインポートで cs を作成し、2 回目（別 scene・同一 cs token）で
        dedup されることを検証する（空 DB でも自己完結）。
        """
        payload1 = _make_payload(ref_data["location"], ref_data["sensor_token"], suffix="d1")
        res1 = await _post_import(client, payload1, ref_data["dataset_id"])
        assert res1.status_code == 200, res1.text
        assert res1.json()["imported_counts"]["calibrated_sensor"] == 1

        # 2 回目: scene/sample/... は別 token、cs だけ 1 回目と同一
        payload2 = _make_payload(ref_data["location"], ref_data["sensor_token"], suffix="d2")
        cs_token = payload1["calibrated_sensor.json"][0]["token"]
        payload2["calibrated_sensor.json"][0]["token"] = cs_token
        for sd in payload2["sample_data.json"]:
            sd["calibrated_sensor_token"] = cs_token
        res2 = await _post_import(client, payload2, ref_data["dataset_id"])
        assert res2.status_code == 200, res2.text
        assert res2.json()["imported_counts"]["calibrated_sensor"] == 0
        assert res2.json()["imported_counts"]["scenes"] == 1

    async def test_dry_run_does_not_insert(self, client: AsyncClient, ref_data: dict[str, str]):
        payload = _make_payload(ref_data["location"], ref_data["sensor_token"])
        res = await _post_import(client, payload, ref_data["dataset_id"], dry_run="true")
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["dry_run"] is True
        assert body["imported_counts"]["scenes"] == 1
        # DB には入っていない
        scene_token = _db_token(ref_data["dataset_id"], payload["scene.json"][0]["token"])
        res2 = await client.get(api_url(f"/api/v1/scenes/{scene_token}", ref_data["dataset_id"]))
        assert res2.status_code == 404

    async def test_same_payload_into_two_datasets(
        self, client: AsyncClient, db_session: AsyncSession, ref_data: dict[str, str],
    ):
        """同一の scene JSON を 2 つの dataset に投入できる（token 衝突しない）."""
        other = Dataset(
            id="00000000-0000-4000-8000-0000000000fd",
            name="test-dataset-2",
            dataset_type="nuscenes",
            version="v1.0-test",
            dataroot="test-dataroot-2",
            map_set_id=ref_data["map_set_id"],
        )
        # 2 つ目の dataset にも同じ location / sensor（source token 同一）を用意する
        db_session.add(other)
        await db_session.flush()
        db_session.add(MapMeta(
            token="map-refdata-002",
            map_set_id=ref_data["map_set_id"],
            location=ref_data["location"],
            version="1.3",
            canvas_edge=[2000.0, 2000.0],
        ))
        db_session.add(Sensor(
            token=make_token_mapper(other.id)(ref_data["sensor_token"]),
            dataset_id=other.id,
            source_token=ref_data["sensor_token"],
            channel="CAM_FRONT",
            modality="camera",
        ))
        await db_session.flush()

        payload = _make_payload(ref_data["location"], ref_data["sensor_token"], suffix="two")
        res1 = await _post_import(client, payload, ref_data["dataset_id"])
        assert res1.status_code == 200, res1.text
        res2 = await _post_import(client, payload, other.id)
        assert res2.status_code == 200, res2.text

        # 同じ source token が dataset ごとに別 token で入っていること
        src = payload["scene.json"][0]["token"]
        token1 = _db_token(ref_data["dataset_id"], src)
        token2 = _db_token(other.id, src)
        assert token1 != token2
        assert (await client.get(
            api_url(f"/api/v1/scenes/{token1}", ref_data["dataset_id"])
        )).status_code == 200
        assert (await client.get(api_url(f"/api/v1/scenes/{token2}", other.id))).status_code == 200
        # dataset を跨いだ参照はできない（他データセットの token は 404）
        assert (await client.get(
            api_url(f"/api/v1/scenes/{token2}", ref_data["dataset_id"])
        )).status_code == 404


class TestSceneImportValidation:
    async def _post(
        self, client: AsyncClient, payload: dict, dataset_id: str
    ) -> tuple[int, list[dict]]:
        res = await _post_import(client, payload, dataset_id)
        detail = res.json().get("detail", [])
        return res.status_code, detail

    async def test_unknown_dataset_id(self, client: AsyncClient, ref_data: dict[str, str]):
        payload = _make_payload(ref_data["location"], ref_data["sensor_token"])
        res = await _post_import(client, payload, "00000000-0000-4000-8000-00000000dead")
        assert res.status_code == 404

    async def test_unknown_location(self, client: AsyncClient, ref_data: dict[str, str]):
        payload = _make_payload("no-such-location", ref_data["sensor_token"])
        status, detail = await self._post(client, payload, ref_data["dataset_id"])
        assert status == 422
        assert any(d["file"] == "log.json" and "location" in d["message"] for d in detail)

    async def test_unknown_sensor_token(self, client: AsyncClient, ref_data: dict[str, str]):
        payload = _make_payload(ref_data["location"], "no-such-sensor")
        status, detail = await self._post(client, payload, ref_data["dataset_id"])
        assert status == 422
        assert any(d["file"] == "calibrated_sensor.json" and "sensor_token" in d["message"]
                   for d in detail)

    async def test_bad_scene_token_in_sample(self, client: AsyncClient, ref_data: dict[str, str]):
        payload = _make_payload(ref_data["location"], ref_data["sensor_token"])
        payload["sample.json"][0]["scene_token"] = "no-such-scene"
        status, detail = await self._post(client, payload, ref_data["dataset_id"])
        assert status == 422
        assert any(d["file"] == "sample.json" and "scene_token" in d["message"] for d in detail)

    async def test_bad_sample_token_in_sample_data(self, client: AsyncClient, ref_data: dict[str, str]):
        payload = _make_payload(ref_data["location"], ref_data["sensor_token"])
        payload["sample_data.json"][0]["sample_token"] = "no-such-sample"
        status, detail = await self._post(client, payload, ref_data["dataset_id"])
        assert status == 422
        assert any(d["file"] == "sample_data.json" and "sample_token" in d["message"] for d in detail)

    async def test_duplicate_scene_token(self, client: AsyncClient, ref_data: dict[str, str]):
        """同一ペイロードの二重インポート（ダブルクリック等）は 422 になる."""
        payload = _make_payload(ref_data["location"], ref_data["sensor_token"], suffix="dup")
        res1 = await _post_import(client, payload, ref_data["dataset_id"])
        assert res1.status_code == 200, res1.text

        status, detail = await self._post(client, payload, ref_data["dataset_id"])
        assert status == 422
        scene_token = payload["scene.json"][0]["token"]
        assert any(d["file"] == "scene.json" and d["token"] == scene_token for d in detail)

    async def test_unparsable_json(self, client: AsyncClient, ref_data: dict[str, str]):
        payload = _make_payload(ref_data["location"], ref_data["sensor_token"])
        files = _to_files(payload)
        files["scenes_file"] = ("scene.json", b"{ not valid json", "application/json")
        res = await client.post(api_url("/api/v1/scenes/import", ref_data["dataset_id"]),
                                files=files, data={"dry_run": "false"})
        assert res.status_code == 422
        detail = res.json()["detail"]
        assert any(d["file"] == "scene.json" for d in detail)


class TestSceneImportWithoutMapSet:
    """マップ未紐付け（datasets.map_set_id が NULL）データセットへの投入."""

    async def _prepare(self, db_session: AsyncSession, dataset_id: str, sensor_source: str):
        """マップ未紐付け dataset に sensor だけ用意する（location の照合先は無い）."""
        db_session.add(Sensor(
            token=make_token_mapper(dataset_id)(sensor_source),
            dataset_id=dataset_id,
            source_token=sensor_source,
            channel="CAM_FRONT",
            modality="camera",
        ))
        await db_session.flush()

    async def test_import_succeeds_with_unknown_location(
        self, client: AsyncClient, db_session: AsyncSession, dataset_without_map_set: str,
    ):
        """map_meta が無いので location 検証はスキップされ、警告付きで成功する."""
        sensor_source = "sensor-nomap-src-001"
        await self._prepare(db_session, dataset_without_map_set, sensor_source)

        payload = _make_payload("town01", sensor_source, suffix="nomap")
        res = await _post_import(client, payload, dataset_without_map_set)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["imported_counts"]["scenes"] == 1
        assert any("location" in w for w in body["warnings"])

    async def test_dry_run_also_reports_warning(
        self, client: AsyncClient, db_session: AsyncSession, dataset_without_map_set: str,
    ):
        sensor_source = "sensor-nomap-src-002"
        await self._prepare(db_session, dataset_without_map_set, sensor_source)

        payload = _make_payload("town01", sensor_source, suffix="nomapdry")
        res = await _post_import(client, payload, dataset_without_map_set, dry_run="true")
        assert res.status_code == 200, res.text
        assert res.json()["warnings"] != []

    async def test_sensor_token_is_still_validated(
        self, client: AsyncClient, db_session: AsyncSession, dataset_without_map_set: str,
    ):
        """location 検証をスキップしても、他の検証（sensor_token）は効いている."""
        payload = _make_payload("town01", "no-such-sensor", suffix="nomapbad")
        res = await _post_import(client, payload, dataset_without_map_set)
        assert res.status_code == 422
        assert any(d["file"] == "calibrated_sensor.json" for d in res.json()["detail"])


class TestSceneImportWarningsWithMapSet:
    async def test_no_warnings_when_map_set_linked(
        self, client: AsyncClient, ref_data: dict[str, str],
    ):
        payload = _make_payload(ref_data["location"], ref_data["sensor_token"], suffix="warn")
        res = await _post_import(client, payload, ref_data["dataset_id"])
        assert res.status_code == 200, res.text
        assert res.json()["warnings"] == []
