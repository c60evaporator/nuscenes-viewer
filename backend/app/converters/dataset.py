"""Dataset / MapSet モデル → API スキーマの変換."""
from app.models.dataset import Dataset
from app.models.map_set import MapSet
from app.schemas.dataset import DatasetResponse, MapSetResponse


class DatasetConverter:
    @staticmethod
    def to_response(dataset: Dataset, map_set_name: str | None) -> DatasetResponse:
        """map_set 名はリポジトリの join / 単発クエリで解決したものを受け取る."""
        return DatasetResponse(
            id=dataset.id,
            name=dataset.name,
            dataset_type=dataset.dataset_type,
            version=dataset.version,
            dataroot=dataset.dataroot,
            description=dataset.description,
            created_at=dataset.created_at,
            map_set_id=dataset.map_set_id,
            map_set_name=map_set_name,
        )

    @staticmethod
    def to_map_set_response(map_set: MapSet) -> MapSetResponse:
        return MapSetResponse.model_validate(map_set)
