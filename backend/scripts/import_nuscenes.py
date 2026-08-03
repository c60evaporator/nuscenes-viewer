"""NuScenes 本体データセットを dataset として DB に投入する CLI.

例:
    python scripts/import_nuscenes.py \
        --dataset-name nuscenes-trainval \
        --dataset-version v1.0-trainval \
        --map-set-name nuscenes-map-v1.3

token は uuid5(dataset_id, 元token) に変換されるため、trainval と mini のように
元 token が衝突するデータセットでも共存できる。マップは投入しない（map_set を参照するだけ）。
"""
import argparse
import asyncio
import logging
import sys

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.json_conversion.to_nusc_db import import_all
from app.repositories.dataset import DatasetRepository, MapSetRepository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)

parser = argparse.ArgumentParser()
parser.add_argument("--dataset-name", required=True, help="作成する dataset の名前（一意）")
parser.add_argument("--dataset-version", default="v1.0-trainval", help="JSON のあるバージョンディレクトリ名")
parser.add_argument("--dataset-type", default="nuscenes", help="'nuscenes' | 'carla' 等")
parser.add_argument("--map-set-name", required=True, help="参照する map_set の名前（事前に作成が必要）")
parser.add_argument("--description", default=None)
parser.add_argument(
    "--overwrite",
    action="store_true",
    help="同名の dataset が既にある場合、配下データごと削除してから再投入する",
)
args = parser.parse_args()


async def prepare_dataset() -> str:
    """datasets 行を作成して ID を返す（--overwrite 時は既存を削除してから作成）."""
    async with AsyncSessionLocal() as db:
        map_set = await MapSetRepository(db).get_by_name(args.map_set_name)
        if map_set is None:
            logger.error(
                "map_set '%s' が見つかりません。先に scripts/import_nuscenes_map.py で作成してください。",
                args.map_set_name,
            )
            sys.exit(1)

        repo = DatasetRepository(db)
        existing = await repo.get_by_name(args.dataset_name)
        if existing is not None:
            if not args.overwrite:
                logger.error(
                    "dataset '%s' は既に存在します（id=%s）。"
                    "別名を指定するか --overwrite を付けてください。",
                    args.dataset_name, existing.id,
                )
                sys.exit(1)
            logger.info("dataset '%s' を削除します（--overwrite）", args.dataset_name)
            counts = await repo.delete_cascade(existing.id)
            logger.info("deleted: %s", counts)

        dataset = await repo.create(
            name=args.dataset_name,
            map_set_id=map_set.id,
            dataset_type=args.dataset_type,
            version=args.dataset_version,
            dataroot=settings.NUSCENES_DATAROOT,
            description=args.description,
        )
        await db.commit()
        logger.info(
            "dataset created: %s (id=%s, map_set=%s)", dataset.name, dataset.id, map_set.name
        )
        return dataset.id


async def main() -> None:
    # AsyncSessionLocal のエンジンはイベントループに紐づくため、
    # 準備と投入を 1 つの asyncio.run（= 1 ループ）で実行する
    dataset_id = await prepare_dataset()
    await import_all(
        dataset_id=dataset_id,
        data_root=settings.NUSCENES_DATAROOT,
        version=args.dataset_version,
    )


asyncio.run(main())
