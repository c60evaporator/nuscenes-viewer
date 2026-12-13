"""MapSet モデル.

マップ一式（nuScenes map expansion、CARLA の世界など）を表す単位。
データセット（datasets）とは独立に管理し、複数データセットが同じ map_set を
参照できるようにすることで、同一マップのジオメトリ重複を避ける。
"""
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MapSet(Base):
    """マップセット（NuScenes map expansion 一式、CARLA の世界等）"""
    __tablename__ = "map_sets"

    id:      Mapped[str] = mapped_column(String, primary_key=True)  # UUID文字列
    name:    Mapped[str] = mapped_column(String, nullable=False, unique=True)
    source:  Mapped[str] = mapped_column(String, nullable=False)          # 'nuscenes' | 'carla' 等
    version: Mapped[str | None] = mapped_column(String, nullable=True)    # '1.3' 等
    # settings.DATA_ROOT からの相対パス（例: 'nuscenes', 'maps1'）。
    # 配下に maps/（basemap PNG）と maps/expansion/（ジオメトリ JSON）を持つ
    # nuScenes 準拠の構造を期待する。
    # dataset とは独立に持つ: map_set は複数 dataset から共有されるため、
    # basemap の位置を dataset.dataroot から導くと共有した瞬間に片方が 404 になる。
    # server_default は付けない（値は必ずインポート経路が明示する）
    dataroot: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at:  Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
