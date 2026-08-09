"""backfill map_meta.basemap_path for standard nuScenes locations

Revision ID: a1c74f9be2d0
Revises: ce6d6079c36f
Create Date: 2026-08-09 00:00:00.000000

GET /maps/{location}/basemap の配信元をエンドポイント内のハードコード表から
map_meta.basemap_path に移したため、既に投入済みの map_set の行を埋める。

対応表は app/lib/basemap.py の NUSCENES_SEMANTIC_PRIOR_BASEMAPS と同じ内容だが、
マイグレーションは適用時点の状態で凍結すべきなので import せずにコピーで持つ。

migrations コンテナは NUSCENES_DATAROOT をマウントしていないため、ファイルの
実在確認はしない（配信時に FileNotFound → 404 になる）。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1c74f9be2d0'
down_revision: Union[str, None] = 'ce6d6079c36f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_BASEMAP_PATHS: dict[str, str] = {
    "boston-seaport":           "maps/36092f0b03a857c6a3403e25b4b7aab3.png",
    "singapore-hollandvillage": "maps/37819e65e09e5547b8a3ceaefba56bb2.png",
    "singapore-onenorth":       "maps/53992ee3023e5494b90c316c183be829.png",
    "singapore-queenstown":     "maps/93406b464a165eaba6d9de76ca09f5da.png",
}


def upgrade() -> None:
    # 既に値が入っている行（新規インポート分）は上書きしないので冪等
    for location, path in _BASEMAP_PATHS.items():
        op.execute(
            sa.text(
                "UPDATE map_meta SET basemap_path = :path "
                "WHERE location = :location AND basemap_path IS NULL"
            ).bindparams(path=path, location=location)
        )


def downgrade() -> None:
    # このマイグレーションで入れた値のみを NULL に戻す
    for location, path in _BASEMAP_PATHS.items():
        op.execute(
            sa.text(
                "UPDATE map_meta SET basemap_path = NULL "
                "WHERE location = :location AND basemap_path = :path"
            ).bindparams(path=path, location=location)
        )
