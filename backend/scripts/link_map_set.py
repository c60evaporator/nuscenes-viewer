"""既存 dataset に map_set を後から紐付ける／解除する CLI.

例:
    python scripts/link_map_set.py --dataset-name X --map-set-name Y
    python scripts/link_map_set.py --dataset-name X --detach
    python scripts/link_map_set.py --dataset-name X --map-set-name Y --force
    python scripts/link_map_set.py --dataset-name X --map-set-name Y --allow-missing-locations

紐付けロジック本体は app/services/map_set_link_service.py にあり、
scripts/import_nuscenes.py / scripts/import_nuscenes_map.py と共有している。
"""
import argparse
import asyncio
import logging
import sys

from app.db.session import AsyncSessionLocal
from app.repositories.dataset import DatasetRepository, MapSetRepository
from app.services.map_set_link_service import (
    MapSetLinkError,
    detach_map_set,
    link_map_set,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)

parser = argparse.ArgumentParser()
parser.add_argument("--dataset-name", required=True, help="対象 dataset の名前")
mode = parser.add_mutually_exclusive_group(required=True)
mode.add_argument("--map-set-name", default=None, help="紐付ける map_set の名前")
mode.add_argument("--detach", action="store_true", help="map_set の紐付けを解除する")
parser.add_argument(
    "--force",
    action="store_true",
    help="既に別の map_set が紐付いている場合に上書きする",
)
parser.add_argument(
    "--allow-missing-locations",
    action="store_true",
    help="dataset の location が map_set に無くても警告のみで続行する",
)
args = parser.parse_args()


async def main() -> None:
    async with AsyncSessionLocal() as db:
        dataset = await DatasetRepository(db).get_by_name(args.dataset_name)
        if dataset is None:
            logger.error("dataset '%s' が見つかりません。", args.dataset_name)
            sys.exit(1)

        if args.detach:
            if dataset.map_set_id is None:
                logger.info("dataset '%s' は既にマップ未紐付けです。", dataset.name)
                return
            await detach_map_set(db, dataset)
            await db.commit()
            logger.info(
                "dataset '%s' (dataroot=%s) の map_set 紐付けを解除しました。",
                dataset.name, dataset.dataroot,
            )
            return

        map_set = await MapSetRepository(db).get_by_name(args.map_set_name)
        if map_set is None:
            logger.error("map_set '%s' が見つかりません。", args.map_set_name)
            sys.exit(1)

        try:
            coverage = await link_map_set(
                db,
                dataset=dataset,
                map_set=map_set,
                force=args.force,
                allow_missing_locations=args.allow_missing_locations,
            )
        except MapSetLinkError as e:
            logger.error("%s", e)
            sys.exit(1)

        await db.commit()
        if coverage.missing:
            logger.warning(
                "map_set '%s' に無い location: %s（--allow-missing-locations 指定のため続行）",
                map_set.name, ", ".join(coverage.missing),
            )
        logger.info(
            "dataset '%s' (dataroot=%s) に map_set '%s' (dataroot=%s) を紐付けました（%s）",
            dataset.name, dataset.dataroot, map_set.name, map_set.dataroot,
            coverage.summary(),
        )


asyncio.run(main())
