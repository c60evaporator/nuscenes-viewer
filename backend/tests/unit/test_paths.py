"""app/lib/paths.py のパス解決・トラバーサル検証テスト.

このモジュールは「DB 由来の値でデータルート外のファイルを読ませない」ための
最後の砦なので、正常系よりも弾けることの検証を厚くする。
"""
import pytest

from app.core.config import settings
from app.lib.paths import (
    UnsafeDataPath,
    data_key,
    require_dataroot_dir,
    resolve_data_path,
    resolve_dataroot,
    validate_relative_path,
)


class TestValidateRelativePath:
    """文字列レベルの検証（ローカルにも S3 にも効くガード）."""

    @pytest.mark.parametrize("relative", [
        "samples/CAM_FRONT/n008-2018.jpg",
        "maps/36092f0b03a857c6a3403e25b4b7aab3.png",
        "maps/expansion/boston-seaport.json",
        "v1.0-mini/scene.json",
        "..foo/bar.json",      # '..' で始まるが '..' セグメントではないので正当
        "a/..b/c.json",
    ])
    def test_accepts_normal_relative_paths(self, relative):
        assert validate_relative_path(relative) == relative

    @pytest.mark.parametrize("relative", [
        "",                             # 空
        "/etc/passwd",                  # 絶対パス
        "../etc/passwd",                # 親へ脱出
        "maps/../../etc/passwd",        # 途中で脱出
        "..",                           # '..' 単体
        "maps/..",
        "maps\\windows.png",            # バックスラッシュ
    ])
    def test_rejects_unsafe_paths(self, relative):
        with pytest.raises(UnsafeDataPath):
            validate_relative_path(relative)


class TestDataKey:
    def test_joins_dataroot_and_relative(self):
        assert data_key("nuscenes", "samples/CAM_FRONT/a.jpg") == "nuscenes/samples/CAM_FRONT/a.jpg"

    def test_tolerates_trailing_slash_on_dataroot(self):
        assert data_key("nuscenes/", "maps/a.png") == "nuscenes/maps/a.png"

    def test_rejects_unsafe_dataroot(self):
        with pytest.raises(UnsafeDataPath):
            data_key("../secrets", "a.jpg")

    def test_rejects_unsafe_relative(self):
        with pytest.raises(UnsafeDataPath):
            data_key("nuscenes", "../../etc/passwd")


class TestResolveDataPath:
    def test_resolves_under_data_root(self):
        path = resolve_data_path("nuscenes", "samples/CAM_FRONT/a.jpg")
        assert str(path) == f"{settings.DATA_ROOT}/nuscenes/samples/CAM_FRONT/a.jpg"

    def test_different_dataroots_resolve_to_different_paths(self):
        """同じ相対パスでも dataroot が違えば別ファイルを指す（複数ルート対応の肝）."""
        a = resolve_data_path("nuscenes", "samples/CAM_FRONT/a.jpg")
        b = resolve_data_path("tractor", "samples/CAM_FRONT/a.jpg")
        assert a != b
        assert a.name == b.name

    @pytest.mark.parametrize("dataroot,relative", [
        ("nuscenes", "../../etc/passwd"),
        ("..", "etc/passwd"),
        ("nuscenes", "/etc/passwd"),
        ("../..", "etc/passwd"),
    ])
    def test_rejects_escape_attempts(self, dataroot, relative):
        with pytest.raises(UnsafeDataPath):
            resolve_data_path(dataroot, relative)

    def test_rejects_symlink_escaping_data_root(self, tmp_path, monkeypatch):
        """データルート内のシンボリックリンクでも外に出られないこと."""
        root = tmp_path / "data"
        (root / "ds").mkdir(parents=True)
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_text("secret")
        (root / "ds" / "link.txt").symlink_to(outside / "secret.txt")

        monkeypatch.setattr(settings, "DATA_ROOT", str(root))
        with pytest.raises(UnsafeDataPath):
            resolve_data_path("ds", "link.txt")

    def test_allows_symlink_staying_inside_data_root(self, tmp_path, monkeypatch):
        """データルート内で完結するシンボリックリンクは通す（実運用でありうる構成）."""
        root = tmp_path / "data"
        (root / "ds").mkdir(parents=True)
        (root / "real.txt").write_text("ok")
        (root / "ds" / "link.txt").symlink_to(root / "real.txt")

        monkeypatch.setattr(settings, "DATA_ROOT", str(root))
        assert resolve_data_path("ds", "link.txt") == (root / "real.txt").resolve()


class TestResolveDataroot:
    def test_resolves_bare_dataroot(self):
        assert str(resolve_dataroot("nuscenes")) == f"{settings.DATA_ROOT}/nuscenes"

    @pytest.mark.parametrize("dataroot", ["..", "../elsewhere", "/etc", ""])
    def test_rejects_unsafe_dataroot(self, dataroot):
        with pytest.raises(UnsafeDataPath):
            resolve_dataroot(dataroot)


class TestRequireDatarootDir:
    """インポート CLI が投入前に呼ぶ検証."""

    def test_returns_path_for_existing_dir(self, tmp_path, monkeypatch):
        (tmp_path / "ds").mkdir()
        monkeypatch.setattr(settings, "DATA_ROOT", str(tmp_path))
        assert require_dataroot_dir("ds") == (tmp_path / "ds").resolve()

    def test_rejects_missing_dir(self, tmp_path, monkeypatch):
        monkeypatch.setattr(settings, "DATA_ROOT", str(tmp_path))
        with pytest.raises(UnsafeDataPath, match="存在しません"):
            require_dataroot_dir("nope")

    def test_rejects_file_instead_of_dir(self, tmp_path, monkeypatch):
        (tmp_path / "afile").write_text("x")
        monkeypatch.setattr(settings, "DATA_ROOT", str(tmp_path))
        with pytest.raises(UnsafeDataPath, match="ディレクトリではありません"):
            require_dataroot_dir("afile")

    def test_rejects_traversal(self, tmp_path, monkeypatch):
        monkeypatch.setattr(settings, "DATA_ROOT", str(tmp_path))
        with pytest.raises(UnsafeDataPath):
            require_dataroot_dir("../outside")
