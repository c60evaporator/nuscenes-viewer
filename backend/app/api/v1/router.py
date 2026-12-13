from fastapi import APIRouter

from app.api.v1.endpoints.annotations import router as annotations_router
from app.api.v1.endpoints.attributes import router as attributes_router
from app.api.v1.endpoints.categories import router as categories_router
from app.api.v1.endpoints.datasets import router as datasets_router
from app.api.v1.endpoints.instances import router as instances_router
from app.api.v1.endpoints.logs import router as logs_router
from app.api.v1.endpoints.maps import router as maps_router
from app.api.v1.endpoints.samples import router as samples_router
from app.api.v1.endpoints.scenes import router as scenes_router
from app.api.v1.endpoints.sensors import router as sensors_router
from app.api.v1.endpoints.visibilities import router as visibilities_router
from app.api.v1.endpoints.export import router as export_router

# dataset スコープのエンドポイントは URL に /datasets/{dataset_id} を含める。
# これを各エンドポイントのデコレータに書かず、ここで include_router の prefix として
# 一括で付けるのは、40 本のデコレータを書き換えずに済み、かつ
# 「どのルーターがスコープ対象か」が 1 画面で見えるため。
# get_dataset()（app/dependencies.py）はこの {dataset_id} を Path から読む。
#
# 新しいエンドポイントを追加するときは、デコレータにプレフィックスを書かず、
# ここでスコープ対象かどうかを振り分けること。
DATASET_SCOPED_PREFIX = "/datasets/{dataset_id}"

router = APIRouter()

# ── dataset スコープ外 ───────────────────────────────────────────────────────
# 「まだ選択していないデータセット」を一覧・参照するためのエンドポイント群
# （/datasets, /datasets/{dataset_id}, /map-sets）。自分自身を dataset スコープに
# 入れると URL が循環するうえ、prefix の {dataset_id} と
# /datasets/{dataset_id} のパラメータ名が衝突して起動時エラーになる。
# 将来 GET /datasets/{dataset_id}/stats のような統計系を足す場合も、
# DATASET_SCOPED_PREFIX ではなくこの datasets_router 側に追加すること。
router.include_router(datasets_router)

# ── dataset スコープ ─────────────────────────────────────────────────────────
router.include_router(scenes_router,       prefix=DATASET_SCOPED_PREFIX)
router.include_router(samples_router,      prefix=DATASET_SCOPED_PREFIX)
router.include_router(annotations_router,  prefix=DATASET_SCOPED_PREFIX)
router.include_router(sensors_router,      prefix=DATASET_SCOPED_PREFIX)
router.include_router(maps_router,         prefix=DATASET_SCOPED_PREFIX)
router.include_router(logs_router,         prefix=DATASET_SCOPED_PREFIX)
router.include_router(categories_router,   prefix=DATASET_SCOPED_PREFIX)
router.include_router(instances_router,    prefix=DATASET_SCOPED_PREFIX)
router.include_router(visibilities_router, prefix=DATASET_SCOPED_PREFIX)
router.include_router(attributes_router,   prefix=DATASET_SCOPED_PREFIX)
router.include_router(export_router,       prefix=DATASET_SCOPED_PREFIX)
