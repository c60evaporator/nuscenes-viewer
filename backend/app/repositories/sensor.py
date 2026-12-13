from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.scene import Sample
from app.models.sensor import CalibratedSensor, EgoPose, SampleData, Sensor


class SensorRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Sensor ────────────────────────────────────────────────────────────────

    async def get_all_sensors(
        self, dataset_id: str, limit: int, offset: int
    ) -> tuple[int, list[Sensor]]:
        total = (await self.db.execute(
            select(func.count()).select_from(Sensor).where(Sensor.dataset_id == dataset_id)
        )).scalar_one()
        result = await self.db.execute(
            select(Sensor)
            .where(Sensor.dataset_id == dataset_id)
            .order_by(Sensor.channel).limit(limit).offset(offset)
        )
        return total, list(result.scalars().all())

    async def get_sensor_by_token(self, token: str, dataset_id: str) -> Sensor | None:
        result = await self.db.execute(
            select(Sensor).where(Sensor.token == token, Sensor.dataset_id == dataset_id)
        )
        return result.scalar_one_or_none()

    # ── CalibratedSensor ──────────────────────────────────────────────────────

    async def get_all_calibrated_sensors(
        self, dataset_id: str, limit: int, offset: int
    ) -> tuple[int, list[CalibratedSensor]]:
        total = (await self.db.execute(
            select(func.count()).select_from(CalibratedSensor)
            .where(CalibratedSensor.dataset_id == dataset_id)
        )).scalar_one()
        result = await self.db.execute(
            select(CalibratedSensor)
            .options(selectinload(CalibratedSensor.sensor))
            .where(CalibratedSensor.dataset_id == dataset_id)
            .order_by(CalibratedSensor.token)
            .limit(limit)
            .offset(offset)
        )
        return total, list(result.scalars().all())

    async def get_calibrated_sensor_by_token(
        self, token: str, dataset_id: str
    ) -> CalibratedSensor | None:
        result = await self.db.execute(
            select(CalibratedSensor)
            .options(selectinload(CalibratedSensor.sensor))
            .where(
                CalibratedSensor.token == token,
                CalibratedSensor.dataset_id == dataset_id,
            )
        )
        return result.scalar_one_or_none()

    # ── EgoPose ───────────────────────────────────────────────────────────────

    async def get_all_ego_poses(
        self, dataset_id: str, limit: int, offset: int
    ) -> tuple[int, list[EgoPose]]:
        total = (await self.db.execute(
            select(func.count()).select_from(EgoPose).where(EgoPose.dataset_id == dataset_id)
        )).scalar_one()
        result = await self.db.execute(
            select(EgoPose)
            .where(EgoPose.dataset_id == dataset_id)
            .order_by(EgoPose.timestamp)
            .limit(limit)
            .offset(offset)
        )
        return total, list(result.scalars().all())

    async def get_ego_pose_by_token(self, token: str, dataset_id: str) -> EgoPose | None:
        result = await self.db.execute(
            select(EgoPose).where(EgoPose.token == token, EgoPose.dataset_id == dataset_id)
        )
        return result.scalar_one_or_none()

    # ── SampleData ────────────────────────────────────────────────────────────

    async def get_sample_data_by_sample(
        self, sample_token: str, dataset_id: str
    ) -> list[SampleData]:
        """指定 Sample のキーフレーム SampleData を返す（is_key_frame=True のみ）。"""
        result = await self.db.execute(
            select(SampleData)
            .options(
                selectinload(SampleData.calibrated_sensor).selectinload(
                    CalibratedSensor.sensor
                ),
                selectinload(SampleData.ego_pose),
            )
            .where(
                SampleData.sample_token == sample_token,
                SampleData.dataset_id == dataset_id,
                SampleData.is_key_frame.is_(True),
            )
            .order_by(SampleData.timestamp)
        )
        return list(result.scalars().all())

    async def get_sample_data_by_scene(
        self, scene_token: str, dataset_id: str, channels: list[str] | None = None
    ) -> list[SampleData]:
        """scene 内全 sample のキーフレーム SampleData を返す（channels 指定時は絞り込み）。"""
        # 起点は SampleData（JOIN 先の calibrated_sensors / sensors には条件を付けない）
        sample_tokens_subq = (
            select(Sample.token)
            .where(Sample.scene_token == scene_token, Sample.dataset_id == dataset_id)
            .scalar_subquery()
        )
        q = (
            select(SampleData)
            .join(CalibratedSensor, SampleData.calibrated_sensor_token == CalibratedSensor.token)
            .join(Sensor, CalibratedSensor.sensor_token == Sensor.token)
            .options(
                selectinload(SampleData.calibrated_sensor).selectinload(
                    CalibratedSensor.sensor
                ),
                selectinload(SampleData.ego_pose),
            )
            .where(
                SampleData.sample_token.in_(sample_tokens_subq),
                SampleData.dataset_id == dataset_id,
                SampleData.is_key_frame.is_(True),
            )
            .order_by(SampleData.timestamp)
        )
        if channels:
            q = q.where(Sensor.channel.in_(channels))
        result = await self.db.execute(q)
        return list(result.scalars().all())

    async def get_sample_data_by_token(
        self, token: str, dataset_id: str
    ) -> SampleData | None:
        result = await self.db.execute(
            select(SampleData).where(
                SampleData.token == token,
                SampleData.dataset_id == dataset_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_ego_pose_by_sample_data_token(
        self, sample_data_token: str, dataset_id: str
    ) -> EgoPose | None:
        # 起点は SampleData（そこから辿る ego_pose は同一 dataset に限定される）
        result = await self.db.execute(
            select(EgoPose)
            .join(SampleData, SampleData.ego_pose_token == EgoPose.token)
            .where(
                SampleData.token == sample_data_token,
                SampleData.dataset_id == dataset_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_camera_sample_data_by_sample(
        self, sample_token: str, dataset_id: str
    ) -> list[SampleData]:
        """指定 Sample の全カメラ SampleData（is_key_frame=True）を返す。
        calibrated_sensor.sensor + ego_pose を eager load。
        """
        # 起点は SampleData（JOIN 先の sensors には dataset 条件を付けない）
        result = await self.db.execute(
            select(SampleData)
            .options(
                selectinload(SampleData.calibrated_sensor).selectinload(
                    CalibratedSensor.sensor
                ),
                selectinload(SampleData.ego_pose),
            )
            .join(CalibratedSensor, SampleData.calibrated_sensor_token == CalibratedSensor.token)
            .join(Sensor, CalibratedSensor.sensor_token == Sensor.token)
            .where(
                SampleData.sample_token == sample_token,
                SampleData.dataset_id == dataset_id,
                Sensor.modality == "camera",
                SampleData.is_key_frame.is_(True),
            )
            .order_by(SampleData.timestamp)
        )
        return list(result.scalars().all())
