"""token の名前空間化ユーティリティ.

nuScenes mini は trainval のサブセットであり token が完全に衝突する。
そのため「インポート時に token を再生成する」方式を採る:

    新token = uuid5(namespace, 元token)

namespace には dataset_id（データ系）または map_set_id（マップ系）を使う。
FK 参照（prev/next, sample_token 等）も同じ関数を通すため、参照整合性は自動的に保たれる。
元 token は各テーブルの source_token カラムに保存する（devkit との照合用）。

この実装をバルクインポート（json_conversion/）と POST /scenes/import
（services/scene_import_service.py）の双方から使い、変換規則を一箇所に集約する。
"""
import uuid
from typing import Callable

TokenMapper = Callable[[str | None], str | None]


def make_token_mapper(namespace_id: str) -> TokenMapper:
    """namespace_id（UUID文字列）を名前空間とする token 変換関数を返す.

    None / 空文字はそのまま None を返す（nuScenes JSON では末尾要素の
    prev/next が "" のため）。
    """
    ns = uuid.UUID(namespace_id)

    def map_token(original: str | None) -> str | None:
        if not original:
            return None
        return str(uuid.uuid5(ns, original))

    return map_token


def map_token_list(mapper: TokenMapper, tokens: list | None) -> list[str]:
    """token リスト（JSON カラムに入る参照リスト）を一括変換する."""
    if not tokens:
        return []
    return [t for t in (mapper(str(x)) for x in tokens) if t is not None]
