"""Map expansion を map_set として DB に投入する CLI.

例:
    # データセット内蔵マップ（--map-set-root にデータセットルートと同じ値を渡す）
    python scripts/import_nuscenes_map.py --map-set-root nuscenes \
        --map-set-name nuscenes-map-v1.3 --map-set-version 1.3

    # データセットから独立したマップ置き場
    python scripts/import_nuscenes_map.py --map-set-root maps1 \
        --map-set-name shared-map-v1.3 --attach-to-dataset my-dataset

map_set は dataset とは独立に管理する。複数データセット（trainval / mini 等）が
同じ map_set を参照することで、同一マップのジオメトリ重複を避ける。

--map-set-root は DATA_ROOT（コンテナ内 /data）からの相対パスで、そのまま
map_sets.dataroot に保存される。**データセットルート相当の粒度**で渡すこと
（'nuscenes/maps' ではなく 'nuscenes'）。独立したマップ置き場の場合も
/data/{map_set_root}/maps/expansion/ という nuScenes の内部構造を保つ規約とする。
"""
import argparse
import asyncio
import logging
import sys

from app.db.session import AsyncSessionLocal
from app.json_conversion.to_map_db import import_all_maps
from app.lib.paths import UnsafeDataPath, require_dataroot_dir
from app.repositories.dataset import DatasetRepository, MapSetRepository
from app.services.map_set_link_service import MapSetLinkError, link_map_set

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)

parser = argparse.ArgumentParser()
parser.add_argument(
    "--map-set-root",
    required=True,
    help="マップのルートフォルダ（DATA_ROOT からの相対パス。例: nuscenes, maps1）。データセットルート相当の粒度で指定する",
)
parser.add_argument("--map-set-name", required=True, help="作成する map_set の名前（一意）")
parser.add_argument("--map-set-version", default=None, help="マップのバージョン（例: 1.3）")
parser.add_argument("--map-set-source", default="nuscenes", help="'nuscenes' | 'carla' 等")
parser.add_argument("--description", default=None)
parser.add_argument(
    "--overwrite",
    action="store_true",
    help="同名の map_set が既にある場合、削除してから再投入する",
)
parser.add_argument(
    "--attach-to-dataset",
    default=None,
    help="投入した map_set を既存 dataset に紐付ける（dataset 名を指定）",
)
parser.add_argument(
    "--force",
    action="store_true",
    help="--attach-to-dataset 時、既に別の map_set が紐付いていても上書きする",
)
parser.add_argument(
    "--allow-missing-locations",
    action="store_true",
    help="--attach-to-dataset 時、dataset の location が map_set に無くても続行する",
)
args = parser.parse_args()


def validate_map_set_root() -> None:
    """--map-set-root の構造を投入前に検証する（途中まで入って失敗する状態を作らない）."""
    try:
        root = require_dataroot_dir(args.map_set_root)
    except UnsafeDataPath as e:
        logger.error("%s", e)
        sys.exit(1)

    if not (root / "maps" / "expansion").is_dir():
        logger.error(
            "マップルート %s の構造が不正です。maps/expansion/ がありません。"
            "--map-set-root にはデータセットルート相当の粒度（例: nuscenes）を指定してください。",
            root,
        )
        sys.exit(1)

    logger.info("map_set_root: %s -> %s", args.map_set_root, root)


async def prepare_map_set() -> str:
    """map_sets 行を作成して ID を返す（--overwrite 時は既存を削除してから作成）.

    --attach-to-dataset 指定時は、マップ投入前に dataset の存在も確認する
    （投入後に紐付けだけ失敗する状態を作らない）。
    """
    async with AsyncSessionLocal() as db:
        if args.attach_to_dataset is not None:
            dataset = await DatasetRepository(db).get_by_name(args.attach_to_dataset)
            if dataset is None:
                logger.error("dataset '%s' が見つかりません。", args.attach_to_dataset)
                sys.exit(1)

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
            dataroot=args.map_set_root,
            source=args.map_set_source,
            version=args.map_set_version,
            description=args.description,
        )
        await db.commit()
        logger.info(
            "map_set created: %s (id=%s, dataroot=%s)",
            map_set.name, map_set.id, map_set.dataroot,
        )
        return map_set.id


async def attach_to_dataset(map_set_id: str) -> None:
    """投入済み map_set を dataset に紐付ける（location 整合性を検証する）."""
    async with AsyncSessionLocal() as db:
        dataset = await DatasetRepository(db).get_by_name(args.attach_to_dataset)
        if dataset is None:
            logger.error("dataset '%s' が見つかりません。", args.attach_to_dataset)
            sys.exit(1)
        map_set = await MapSetRepository(db).get_by_id(map_set_id)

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


async def main() -> None:
    # AsyncSessionLocal のエンジンはイベントループに紐づくため、
    # 準備と投入を 1 つの asyncio.run（= 1 ループ）で実行する
    validate_map_set_root()
    map_set_id = await prepare_map_set()
    await import_all_maps(
        map_set_id=map_set_id,
        map_set_root=args.map_set_root,
    )
    if args.attach_to_dataset is not None:
        await attach_to_dataset(map_set_id)


asyncio.run(main())
