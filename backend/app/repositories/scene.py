from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.scene import Log, Sample, Scene
from app.models.sensor import CalibratedSensor, SampleData, Sensor


class SceneRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_all(
        self, dataset_id: str, limit: int, offset: int, log_token: str | None = None
    ) -> tuple[int, list[Scene]]:
        q = (
            select(Scene)
            .options(selectinload(Scene.log))
            .where(Scene.dataset_id == dataset_id)
            .order_by(Scene.name)
        )
        count_q = select(func.count()).select_from(Scene).where(Scene.dataset_id == dataset_id)
        if log_token is not None:
            q = q.where(Scene.log_token == log_token)
            count_q = count_q.where(Scene.log_token == log_token)

        total = (await self.db.execute(count_q)).scalar_one()
        scenes = list((await self.db.execute(q.limit(limit).offset(offset))).scalars().all())
        return total, scenes

    async def get_by_token(self, token: str, dataset_id: str) -> Scene | None:
        result = await self.db.execute(
            select(Scene)
            .options(selectinload(Scene.log))
            .where(Scene.token == token, Scene.dataset_id == dataset_id)
        )
        return result.scalar_one_or_none()

    async def get_sample_by_token(self, token: str, dataset_id: str) -> Sample | None:
        result = await self.db.execute(
            select(Sample).where(Sample.token == token, Sample.dataset_id == dataset_id)
        )
        return result.scalar_one_or_none()

    async def get_samples_by_scene(self, scene_token: str, dataset_id: str) -> list[Sample]:
        result = await self.db.execute(
            select(Sample)
            .where(Sample.scene_token == scene_token, Sample.dataset_id == dataset_id)
            .order_by(Sample.timestamp)
        )
        return list(result.scalars().all())

    async def get_all_logs(
        self, dataset_id: str, limit: int, offset: int
    ) -> tuple[int, list[Log]]:
        total = (await self.db.execute(
            select(func.count()).select_from(Log).where(Log.dataset_id == dataset_id)
        )).scalar_one()
        result = await self.db.execute(
            select(Log)
            .where(Log.dataset_id == dataset_id)
            .order_by(Log.date_captured)
            .limit(limit)
            .offset(offset)
        )
        return total, list(result.scalars().all())

    async def get_ego_poses_by_scene(
        self, scene_token: str, dataset_id: str
    ) -> list[SampleData]:
        """scene 内の各 sample につき 1 件の SampleData（is_key_frame=True）を返す。
        DISTINCT ON (sample_token) を使い、LIDAR_TOP の SampleData が存在する場合は
        それを優先し、存在しない場合は最も古いキーフレームを選ぶ。
        """
        # 起点は Sample（sample_tokens を dataset_id で絞れば、それを参照する
        # sample_data / calibrated_sensors / sensors も同一 dataset に限定される）
        sample_tokens_subq = (
            select(Sample.token)
            .where(Sample.scene_token == scene_token, Sample.dataset_id == dataset_id)
            .scalar_subquery()
        )
        lidar_top_priority = case(
            (Sensor.channel == "LIDAR_TOP", 0),
            else_=1,
        )
        result = await self.db.execute(
            select(SampleData)
            .join(CalibratedSensor, SampleData.calibrated_sensor_token == CalibratedSensor.token)
            .join(Sensor, CalibratedSensor.sensor_token == Sensor.token)
            .options(selectinload(SampleData.ego_pose))
            .where(
                SampleData.sample_token.in_(sample_tokens_subq),
                SampleData.is_key_frame.is_(True),
            )
            .order_by(SampleData.sample_token, lidar_top_priority, SampleData.timestamp)
            .distinct(SampleData.sample_token)
        )
        return list(result.scalars().all())
