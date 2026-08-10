"""export_token_map のキー名ルールと変換のユニットテスト.

DB を使わない部分（どのフィールドを token とみなすか / どう置換するか）を固める。
DB 引きと end-to-end は tests/integration/test_api_export.py 側で検証する。
"""
from app.services.export_token_map import (
    collect_tokens,
    is_token_key,
    is_token_list_key,
    translate_records,
)

# builder が実際に出力する token フィールドの全量（調査で確定した 18 種）。
# builder に新しい token フィールドが増えたらここにも足すこと。
_SCALAR_TOKEN_FIELDS = [
    "token", "prev", "next",
    "log_token", "scene_token", "sample_token", "instance_token",
    "ego_pose_token", "calibrated_sensor_token", "sensor_token",
    "category_token", "visibility_token",
    "first_sample_token", "last_sample_token",
    "first_annotation_token", "last_annotation_token",
]
_LIST_TOKEN_FIELDS = ["log_tokens", "attribute_tokens"]

# 変換してはいけないフィールド（builder が出力する非 token フィールド）
_NON_TOKEN_FIELDS = [
    "name", "description", "timestamp", "filename", "fileformat",
    "is_key_frame", "height", "width", "translation", "rotation", "size",
    "num_lidar_pts", "num_radar_pts", "nbr_samples", "nbr_annotations",
    "level", "channel", "modality", "location", "vehicle", "logfile",
    "date_captured", "camera_intrinsic", "category",
]


class TestKeyPolicy:
    def test_scalar_token_fields_are_detected(self):
        for key in _SCALAR_TOKEN_FIELDS:
            assert is_token_key(key), key

    def test_list_token_fields_are_detected(self):
        for key in _LIST_TOKEN_FIELDS:
            assert is_token_list_key(key), key

    def test_list_fields_are_not_treated_as_scalar(self):
        """*_tokens が *_token 判定に紛れ込まないこと。"""
        for key in _LIST_TOKEN_FIELDS:
            assert not is_token_key(key), key

    def test_non_token_fields_are_ignored(self):
        """map.json の category（'semantic_prior' 固定文字列）を含め誤爆しないこと。"""
        for key in _NON_TOKEN_FIELDS:
            assert not is_token_key(key), key
            assert not is_token_list_key(key), key


class TestCollectTokens:
    def test_collects_scalar_and_list_tokens(self):
        records = {
            "scene.json": [{
                "token": "s1", "log_token": "l1", "name": "scene-0001",
                "first_sample_token": "sa1", "last_sample_token": "sa2",
            }],
            "map.json": [{"token": "m1", "log_tokens": ["l1", "l2"], "category": "semantic_prior"}],
        }
        assert collect_tokens(records) == {"s1", "l1", "sa1", "sa2", "m1", "l2"}

    def test_skips_empty_strings(self):
        """nuScenes は chain の端を "" で表すので、これは token として拾わない。"""
        records = {"sample.json": [{"token": "sa1", "prev": "", "next": ""}]}
        assert collect_tokens(records) == {"sa1"}

    def test_ignores_non_token_values(self):
        records = {"scene.json": [{"token": "s1", "nbr_samples": 39, "name": "x"}]}
        assert collect_tokens(records) == {"s1"}


class TestTranslateRecords:
    def test_translates_scalar_and_list_fields(self):
        records = {
            "scene.json": [{"token": "s1", "log_token": "l1", "name": "scene-0001"}],
            "map.json":   [{"token": "m1", "log_tokens": ["l1", "l2"]}],
        }
        out = translate_records(records, {"s1": "S1", "l1": "L1", "l2": "L2", "m1": "M1"})
        assert out["scene.json"][0] == {"token": "S1", "log_token": "L1", "name": "scene-0001"}
        assert out["map.json"][0]   == {"token": "M1", "log_tokens": ["L1", "L2"]}

    def test_translates_prev_and_next(self):
        """prev / next は "_token" で終わらない特例。回帰しやすいので単独で固定する。"""
        records = {"sample.json": [{"token": "b", "prev": "a", "next": "c"}]}
        out = translate_records(records, {"a": "A", "b": "B", "c": "C"})
        assert out["sample.json"][0] == {"token": "B", "prev": "A", "next": "C"}

    def test_unmapped_token_falls_back_to_itself(self):
        """source_token が NULL のレコード（ユーザー追加分）は名前空間化後の token のまま。"""
        records = {"sample_annotation.json": [{"token": "userhex", "instance_token": "i1"}]}
        out = translate_records(records, {"i1": "I1"})
        assert out["sample_annotation.json"][0] == {"token": "userhex", "instance_token": "I1"}

    def test_empty_string_stays_empty(self):
        """"" を辞書に引かせて None などに化けさせないこと。"""
        records = {"sample.json": [{"token": "s", "prev": "", "next": ""}]}
        out = translate_records(records, {"s": "S", "": "BROKEN"})
        assert out["sample.json"][0] == {"token": "S", "prev": "", "next": ""}

    def test_non_token_values_are_untouched(self):
        records = {"sample_data.json": [{
            "token": "sd1", "filename": "samples/CAM_FRONT/x.jpg",
            "translation": [1.0, 2.0, 3.0], "is_key_frame": True, "height": 900,
        }]}
        out = translate_records(records, {"sd1": "SD1"})
        assert out["sample_data.json"][0] == {
            "token": "SD1", "filename": "samples/CAM_FRONT/x.jpg",
            "translation": [1.0, 2.0, 3.0], "is_key_frame": True, "height": 900,
        }

    def test_empty_map_returns_records_unchanged(self):
        records = {"scene.json": [{"token": "s1"}]}
        assert translate_records(records, {}) == records

    def test_does_not_mutate_input(self):
        records = {"scene.json": [{"token": "s1"}]}
        translate_records(records, {"s1": "S1"})
        assert records["scene.json"][0]["token"] == "s1"
