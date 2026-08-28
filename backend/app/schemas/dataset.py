"""datasets / map_sets の API スキーマ（models/dataset.py, models/map_set.py に対応）."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class MapSetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:          str
    name:        str
    source:      str
    version:     str | None = None
    # DATA_ROOT からの相対パス（例: 'nuscenes', 'maps1'）
    dataroot:    str
    description: str | None = None
    created_at:  datetime


class DatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:           str
    name:         str
    dataset_type: str
    version:      str | None = None
    dataroot:     str  # DATA_ROOT からの相対パス（例: 'nuscenes', 'tractor'）
    description:  str | None = None
    created_at:   datetime
    # マップ未紐付けの場合はどちらも None
    map_set_id:   str | None = None
    map_set_name: str | None = None


class DatasetStatsResponse(BaseModel):
    """データセットの統計情報（Change Dataset モーダルの詳細ペイン用）.

    各件数は対応する一覧エンドポイントの `total` と一致する定義にしてある
    （画面間で数字が食い違わないようにするため）。詳細は
    app/services/dataset_stats_service.py を参照。
    """

    scene_count:      int
    sample_count:     int
    instance_count:   int
    annotation_count: int
    log_count:        int
    locations:        list[str]
    map_set_name:     str | None = None
    sensor_channels:  list[str]
