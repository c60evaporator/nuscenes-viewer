"""データファイルのパス解決とパス検証を一元化するモジュール.

このアプリのデータは「どのルートフォルダにあるか（dataroot）」と
「そのルートからの相対パス（relative）」の 2 つで一意に決まる。
dataroot は datasets.dataroot / map_sets.dataroot が持つ **DATA_ROOT からの相対パス**で、
relative は sample_data.filename や map_meta.basemap_path。

この 2 つの組から 3 経路すべてが導ける（相対パスが共通の通貨になっている）:

    実ファイル:   DATA_ROOT / {dataroot} / {relative}     … resolve_data_path()
    S3 キー:      data/{dataroot}/{relative}              … lib/storage.get_s3_key()
    CloudFront:   {URL}/data/{dataroot}/{relative}        … lib/storage.get_cloudfront_url()

dataroot に絶対パスを入れてはいけない。入れるとローカルとクラウドで解決が分岐し、
ここに集約した意味が無くなる。

`Path(settings.DATA_ROOT) / ...` の直接組み立ては**このファイル以外に書かない**こと。
"""
from pathlib import Path

from app.core.config import settings


class UnsafeDataPath(ValueError):
    """dataroot / 相対パスがデータルート外を指していた場合に送出する."""


def validate_relative_path(relative: str) -> str:
    """相対パスを文字列レベルで検証して返す（ローカル / S3 の両方で使う）.

    ローカルには実ファイルの解決（resolve_data_path）があるが、aws 環境には
    実体が無いのでこの文字列検証だけが S3 キーの前置き（data/）を守るガードになる。
    そのため実ファイル解決とは別の関数として独立させている。

    弾くもの: 空文字 / 絶対パス / バックスラッシュ / '..' セグメント。
    """
    if not relative or relative.startswith("/") or "\\" in relative:
        raise UnsafeDataPath(f"Invalid relative path: {relative!r}")
    if Path(relative).is_absolute():
        raise UnsafeDataPath(f"Invalid relative path: {relative!r}")
    # '..' は単体セグメントとしてのみ危険（'..foo' というファイル名は正当）
    if any(part == ".." for part in Path(relative).parts):
        raise UnsafeDataPath(f"Invalid relative path: {relative!r}")
    return relative


def data_key(dataroot: str, relative: str) -> str:
    """'{dataroot}/{relative}' を返す（S3 キー / CloudFront URL の共通部分）.

    両方を検証してから連結するので、呼び出し側で個別に検証しなくてよい。
    """
    validate_relative_path(dataroot)
    validate_relative_path(relative)
    return f"{dataroot.rstrip('/')}/{relative}"


def resolve_data_path(dataroot: str, relative: str) -> Path:
    """DATA_ROOT / dataroot / relative を解決する（ローカル環境専用）.

    dataroot: datasets.dataroot または map_sets.dataroot（DATA_ROOT からの相対パス）
    relative: sample_data.filename または map_meta.basemap_path

    パストラバーサル対策として、解決後のパスが DATA_ROOT 配下に収まることを検証し、
    外に出る場合は UnsafeDataPath を送出する。DATA_ROOT 側も resolve() してから
    比較するため、データルート自体がシンボリックリンクでも正しく判定でき、
    かつ配下のシンボリックリンクによる脱出も弾ける。
    """
    key = data_key(dataroot, relative)
    root = Path(settings.DATA_ROOT).resolve()
    # ファイルが未配置でも判定できるよう、実体の有無に依らず正規化して比較する
    resolved = (root / key).resolve()
    if not resolved.is_relative_to(root):
        raise UnsafeDataPath(f"Path escapes DATA_ROOT: {key!r}")
    return resolved


def resolve_dataroot(dataroot: str) -> Path:
    """DATA_ROOT / dataroot を解決する（インポート時のルート検証用）.

    relative を伴わない dataroot 単体の検証に使う。判定規則は resolve_data_path と同じ。
    """
    validate_relative_path(dataroot)
    root = Path(settings.DATA_ROOT).resolve()
    resolved = (root / dataroot).resolve()
    if not resolved.is_relative_to(root):
        raise UnsafeDataPath(f"Path escapes DATA_ROOT: {dataroot!r}")
    return resolved


def require_dataroot_dir(dataroot: str) -> Path:
    """dataroot が実在するディレクトリであることを確認して絶対パスを返す.

    インポート CLI が**投入前に**呼ぶ検証。トラバーサルとデータルート外への
    脱出は resolve_dataroot が弾き、ここでは実在とディレクトリ性だけを見る。
    見つからない場合は分かりやすいメッセージの UnsafeDataPath を送出する。
    """
    resolved = resolve_dataroot(dataroot)
    if not resolved.exists():
        raise UnsafeDataPath(
            f"データルートが存在しません: {resolved} "
            f"(DATA_ROOT={settings.DATA_ROOT}, 指定={dataroot!r})"
        )
    if not resolved.is_dir():
        raise UnsafeDataPath(f"データルートがディレクトリではありません: {resolved}")
    return resolved
