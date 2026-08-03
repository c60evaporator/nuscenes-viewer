"""make datasets map_set_id nullable

Revision ID: ce6d6079c36f
Revises: b46eb1edc3e5
Create Date: 2026-08-03 04:17:56.044435

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import geoalchemy2


# revision identifiers, used by Alembic.
revision: str = 'ce6d6079c36f'
down_revision: Union[str, None] = 'b46eb1edc3e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # マップなしでのデータセット登録を許可する（後から link_map_set.py で紐付ける）
    op.alter_column(
        "datasets", "map_set_id",
        existing_type=sa.String(),
        nullable=True,
    )


def downgrade() -> None:
    # map_set_id が NULL の datasets 行が残っていると NOT NULL 化に失敗する。
    # 先に scripts/link_map_set.py で map_set を紐付けるか、該当 dataset を削除すること。
    op.alter_column(
        "datasets", "map_set_id",
        existing_type=sa.String(),
        nullable=False,
    )
