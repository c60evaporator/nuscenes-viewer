"""OpenAPI 上のパス一覧と dataset スコープ規約の突き合わせ.

app/api/v1/router.py の規約（dataset スコープのルーターは DATASET_SCOPED_PREFIX を
付けて登録する）は、コメントだけでは守られない。FastAPI は「Path 宣言なのに
ルートにその変数が無い」を起動時に検査しないため（fastapi/dependencies/utils.py の
アサートは is_path_param → params.Path の一方向のみ）、prefix の付け忘れは
起動時エラーではなく **そのエンドポイントを叩いたときの 422** として現れる。

判定は生成済みの OpenAPI スキーマだけを見る（app.routes の内部構造は FastAPI の
バージョンで変わるため）。prefix を付け忘れると、パスに {dataset_id} が無いのに
`in: path` の dataset_id パラメータを持つ operation ができるので、そこで検出できる。

突き合わせは双方向:
  1. dataset_id を path パラメータに持つ operation は、パスにも {dataset_id} がある
  2. パスに {dataset_id} が無いのは許可リストのものだけ
"""
from app.main import app

# dataset スコープの外に置くことが意図的に決まっているパス。
# ここを増やすときは「なぜ dataset に閉じないのか」を必ず添えること。
_UNSCOPED_PATHS = {
    "/health",                          # ヘルスチェック（API 以前）
    "/api/v1/datasets",                 # 選択前のデータセット一覧
    "/api/v1/datasets/{dataset_id}",    # 選択前のデータセット詳細
    "/api/v1/map-sets",                 # マップ一式の一覧（dataset に紐付く前）
}

_HTTP_METHODS = {"get", "put", "post", "delete", "patch", "head", "options", "trace"}


def _paths() -> dict[str, dict]:
    return app.openapi()["paths"]


def _has_dataset_path_param(operation: dict) -> bool:
    return any(
        p.get("name") == "dataset_id" and p.get("in") == "path"
        for p in operation.get("parameters", [])
    )


def test_scoped_operations_have_dataset_id_in_path():
    """CurrentDataset を使う operation は必ず {dataset_id} を URL に持つこと。

    落ちる典型例: endpoints/ に新しいルーターを足したが、router.py で
    DATASET_SCOPED_PREFIX を付け忘れた（この状態だと実行時に 422 になる）。
    """
    broken = [
        f"{method.upper()} {path}"
        for path, ops in _paths().items()
        for method, operation in ops.items()
        if method in _HTTP_METHODS
        and _has_dataset_path_param(operation)
        and "{dataset_id}" not in path
    ]
    assert not broken, (
        "dataset_id を path パラメータとして要求するのに URL に {dataset_id} が"
        " 無い operation があります。router.py で DATASET_SCOPED_PREFIX を"
        f" 付けて登録してください: {broken}"
    )


def test_no_unexpected_unscoped_path():
    """{dataset_id} を持たないパスは許可リストのものだけであること。

    落ちる典型例: dataset に閉じるべきエンドポイントを、CurrentDataset を
    使わずに（＝スコープ漏れのまま）追加した。
    """
    unscoped = {p for p in _paths() if "{dataset_id}" not in p} - _UNSCOPED_PATHS
    assert not unscoped, (
        "dataset スコープ外のパスが増えています。意図的なら _UNSCOPED_PATHS に"
        f" 理由付きで追加してください: {sorted(unscoped)}"
    )


def test_unscoped_allowlist_has_no_stale_entry():
    """許可リストに実在しないパスが残っていないこと（リネーム時の取りこぼし防止）。"""
    missing = _UNSCOPED_PATHS - set(_paths())
    assert not missing, sorted(missing)


def test_dataset_scoped_paths_are_actually_scoped():
    """スコープ側のパスが /api/v1/datasets/{dataset_id}/... の形になっていること。"""
    bad = [
        p for p in _paths()
        if "{dataset_id}" in p and not p.startswith("/api/v1/datasets/{dataset_id}/")
    ]
    # /api/v1/datasets/{dataset_id} 自体（スコープ外の詳細取得）は除く
    bad = [p for p in bad if p != "/api/v1/datasets/{dataset_id}"]
    assert not bad, bad


def test_query_dataset_id_is_gone():
    """dataset_id をクエリで受け取る operation が残っていないこと（旧方式の残骸検出）。"""
    leftovers = [
        f"{method.upper()} {path}"
        for path, ops in _paths().items()
        for method, operation in ops.items()
        if method in _HTTP_METHODS
        and any(
            p.get("name") == "dataset_id" and p.get("in") == "query"
            for p in operation.get("parameters", [])
        )
    ]
    assert not leftovers, leftovers
