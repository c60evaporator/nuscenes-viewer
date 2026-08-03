"""Dataset モデル.

データセット（nuscenes-trainval, nuscenes-mini, CARLA 出力等）を表す単位。
データ系の全テーブルは dataset_id でこのテーブルに紐づく。

マップは datasets ではなく map_sets に紐づく（複数データセットで共有するため）。
datasets.map_set_id は「このデータセットがどのマップ一式を使うか」を表し、
NULL（マップ未紐付け）も許容する。
"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Dataset(Base):
    """データセット（nuscenes-trainval, nuscenes-mini, CARLA出力等）"""
    __tablename__ = "datasets"

    id:   Mapped[str] = mapped_column(String, primary_key=True)  # UUID文字列
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    # 'nuscenes' | 'carla' 等。インポート形式の判別に使用
    dataset_type: Mapped[str] = mapped_column(String, nullable=False)
    version:      Mapped[str | None] = mapped_column(String, nullable=True)  # 'v1.0-trainval' 等
    dataroot:     Mapped[str | None] = mapped_column(String, nullable=True)  # ファイルルートパス
    description:  Mapped[str | None] = mapped_column(String, nullable=True)
    # 参照中の map_set を誤って消せないよう RESTRICT。
    # NULL = マップ未紐付け（マップなしでデータセットを登録し、後から
    # scripts/link_map_set.py で紐付けられる）
    map_set_id:   Mapped[str | None] = mapped_column(
        ForeignKey("map_sets.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    created_at:   Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
