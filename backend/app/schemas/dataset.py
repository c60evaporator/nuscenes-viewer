"""datasets / map_sets の API スキーマ（models/dataset.py, models/map_set.py に対応）."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class MapSetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:          str
    name:        str
    source:      str
    version:     str | None = None
    description: str | None = None
    created_at:  datetime


class DatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:           str
    name:         str
    dataset_type: str
    version:      str | None = None
    dataroot:     str | None = None
    description:  str | None = None
    created_at:   datetime
    # マップ未紐付けの場合はどちらも None
    map_set_id:   str | None = None
    map_set_name: str | None = None
