"""Map expansion を map_set として DB に投入する CLI.

例:
    python scripts/import_nuscenes_map.py --map-set-name nuscenes-map-v1.3 --map-set-version 1.3

map_set は dataset とは独立に管理する。複数データセット（trainval / mini 等）が
同じ map_set を参照することで、同一マップのジオメトリ重複を避ける。
"""
import argparse
import asyncio
import logging
import sys

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.json_conversion.to_map_db import import_all_maps
from app.repositories.dataset import MapSetRepository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)

parser = argparse.ArgumentParser()
parser.add_argument("--map-set-name", required=True, help="作成する map_set の名前（一意）")
parser.add_argument("--map-set-version", default=None, help="マップのバージョン（例: 1.3）")
parser.add_argument("--map-set-source", default="nuscenes", help="'nuscenes' | 'carla' 等")
parser.add_argument("--description", default=None)
parser.add_argument(
    "--overwrite",
    action="store_true",
    help="同名の map_set が既にある場合、削除してから再投入する",
)
args = parser.parse_args()


async def prepare_map_set() -> str:
    """map_sets 行を作成して ID を返す（--overwrite 時は既存を削除してから作成）."""
    async with AsyncSessionLocal() as db:
        repo = MapSetRepository(db)
        existing = await repo.get_by_name(args.map_set_name)
        if existing is not None:
            if not args.overwrite:
                logger.error(
                    "map_set '%s' は既に存在します（id=%s）。"
                    "別名を指定するか --overwrite を付けてください。",
                    args.map_set_name, existing.id,
                )
                sys.exit(1)
            logger.info("map_set '%s' を削除します（--overwrite）", args.map_set_name)
            counts = await repo.delete_cascade(existing.id)
            logger.info("deleted: %s", counts)

        map_set = await repo.create(
            name=args.map_set_name,
            source=args.map_set_source,
            version=args.map_set_version,
            description=args.description,
        )
        await db.commit()
        logger.info("map_set created: %s (id=%s)", map_set.name, map_set.id)
        return map_set.id


async def main() -> None:
    # AsyncSessionLocal のエンジンはイベントループに紐づくため、
    # 準備と投入を 1 つの asyncio.run（= 1 ループ）で実行する
    map_set_id = await prepare_map_set()
    await import_all_maps(
        map_set_id=map_set_id,
        data_root=settings.NUSCENES_DATAROOT,
    )


asyncio.run(main())
