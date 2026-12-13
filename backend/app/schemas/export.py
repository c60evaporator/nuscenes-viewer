"""GET /api/v1/datasets/{dataset_id}/export/nuscenes の API スキーマ."""
from enum import Enum


class TokenFormat(str, Enum):
    """エクスポート JSON に出力する token の空間.

    SOURCE:
        元データセットの token（source_token）。devkit や公開ベンチマーク結果と
        照合できる。POST /scenes/import も source 空間の token を前提にしているので、
        本アプリへ取り込み直す場合もこちらを使う。
    INTERNAL:
        名前空間化後の token（DB の主キーそのもの）。DB / pgAdmin と突き合わせて
        調査するためのもので、そのまま再インポートすると uuid5 が二重に掛かる。
    """

    SOURCE   = "source"
    INTERNAL = "internal"
