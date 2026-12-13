"""NuScenes 本体データセットを dataset として DB に投入する CLI.

例:
    # マップ一式を参照する場合
    python scripts/import_nuscenes.py \
        --dataset-root nuscenes \
        --dataset-name nuscenes-trainval \
        --dataset-version v1.0-trainval \
        --map-set-name nuscenes-map-v1.3

    # マップなしで登録する場合（後から scripts/link_map_set.py で紐付けられる）
    python scripts/import_nuscenes.py \
        --dataset-root tractor \
        --dataset-name my-dataset --dataset-version v1.0-mini

--dataset-root は DATA_ROOT（コンテナ内 /data）からの相対パスで、そのまま
datasets.dataroot に保存される。データセットごとに別のルートフォルダを指せる。

token は uuid5(dataset_id, 元token) に変換されるため、trainval と mini のように
元 token が衝突するデータセットでも共存できる。マップは投入しない（map_set を参照するだけ）。
"""
import argparse
import asyncio
import logging
import sys

from app.db.session import AsyncSessionLocal
from app.json_conversion.to_nusc_db import import_all, read_log_locations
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
    "--dataset-root",
    required=True,
    help="データセットのルートフォルダ（DATA_ROOT からの相対パス。例: nuscenes）",
)
parser.add_argument("--dataset-name", required=True, help="作成する dataset の名前（一意）")
parser.add_argument("--dataset-version", default="v1.0-trainval", help="JSON のあるバージョンディレクトリ名")
parser.add_argument("--dataset-type", default="nuscenes", help="'nuscenes' | 'carla' 等")
parser.add_argument(
    "--map-set-name",
    default=None,
    help="参照する map_set の名前（事前に作成が必要）。省略時はマップ未紐付けで作成する",
)
parser.add_argument(
    "--allow-missing-locations",
    action="store_true",
    help="log.json の location が map_set に無くても警告のみで続行する",
)
parser.add_argument("--description", default=None)
parser.add_argument(
    "--overwrite",
    action="store_true",
    help="同名の dataset が既にある場合、配下データごと削除してから再投入する",
)
args = parser.parse_args()


def validate_dataset_root() -> None:
    """--dataset-root の構造を投入前に検証する（途中まで入って失敗する状態を作らない）."""
    try:
        root = require_dataroot_dir(args.dataset_root)
    except UnsafeDataPath as e:
        logger.error("%s", e)
        sys.exit(1)

    missing = [d for d in ("samples", args.dataset_version) if not (root / d).is_dir()]
    if missing:
        logger.error(
            "データセットルート %s の構造が不正です。次のディレクトリがありません: %s",
            root, ", ".join(missing),
        )
        sys.exit(1)

    # sweeps は未配布のケースがあるため警告のみで続行する
    if not (root / "sweeps").is_dir():
        logger.warning("%s に sweeps/ がありません（キーフレーム以外は参照できません）", root)

    logger.info("dataset_root: %s -> %s", args.dataset_root, root)


async def prepare_dataset() -> str:
    """datasets 行を作成して ID を返す（--overwrite 時は既存を削除してから作成）.

    map_set 指定時の location 検証はここ（データ投入前）で行う。
    """
    async with AsyncSessionLocal() as db:
        map_set = None
        if args.map_set_name is not None:
            map_set = await MapSetRepository(db).get_by_name(args.map_set_name)
            if map_set is None:
                logger.error(
                    "map_set '%s' が見つかりません。先に scripts/import_nuscenes_map.py で作成してください。",
                    args.map_set_name,
                )
                sys.exit(1)
        else:
            logger.info(
                "--map-set-name が指定されていないため、マップ未紐付けの dataset として作成します"
                "（後から scripts/link_map_set.py で紐付けられます）"
            )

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
            map_set_id=None,
            dataset_type=args.dataset_type,
            version=args.dataset_version,
            dataroot=args.dataset_root,
            description=args.description,
        )

        if map_set is not None:
            # 投入前に log.json の location を検証する（途中まで入って失敗する状態を作らない）
            locations = read_log_locations(args.dataset_root, args.dataset_version)
            try:
                coverage = await link_map_set(
                    db,
                    dataset=dataset,
                    map_set=map_set,
                    allow_missing_locations=args.allow_missing_locations,
                    required_locations=locations,
                )
            except MapSetLinkError as e:
                logger.error("%s", e)
                sys.exit(1)
            if coverage.missing:
                logger.warning(
                    "map_set '%s' に無い location: %s（--allow-missing-locations 指定のため続行）",
                    map_set.name, ", ".join(coverage.missing),
                )
            logger.info("map_set '%s' を紐付けました（%s）", map_set.name, coverage.summary())

        await db.commit()
        logger.info(
            "dataset created: %s (id=%s, dataroot=%s, map_set=%s)",
            dataset.name, dataset.id, dataset.dataroot,
            f"{map_set.name} (dataroot={map_set.dataroot})" if map_set else "(なし)",
        )
        return dataset.id


async def main() -> None:
    # AsyncSessionLocal のエンジンはイベントループに紐づくため、
    # 準備と投入を 1 つの asyncio.run（= 1 ループ）で実行する
    validate_dataset_root()
    dataset_id = await prepare_dataset()
    await import_all(
        dataset_id=dataset_id,
        dataset_root=args.dataset_root,
        version=args.dataset_version,
    )


asyncio.run(main())
