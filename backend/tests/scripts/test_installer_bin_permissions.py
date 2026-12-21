"""The installer lets the user that runs Trailarr write the `bin` folder, so
Trailarr can keep ffmpeg up to date there. On Windows the app runs as the
user with RunLevel Limited, and `C:\\Program Files` is read-only for that
user. On macOS the installer runs as root and the service as the user."""

import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
INSTALL_ROOT = REPO_ROOT / "scripts" / "install"


def _load(name: str):
    if str(INSTALL_ROOT) not in sys.path:
        sys.path.insert(0, str(INSTALL_ROOT))
    spec = importlib.util.spec_from_file_location(
        f"trailarr_installer_{name}", INSTALL_ROOT / "platforms" / f"{name}.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except ImportError as e:  # e.g. `pwd` on Windows
        pytest.skip(f"{name} installer cannot load here: {e}")
    return module


def test_windows_grants_the_user_modify_on_bin(monkeypatch, tmp_path):
    windows = _load("windows")
    # No __init__: the test needs only bin_dir.
    installer = object.__new__(windows.WindowsInstaller)
    installer.bin_dir = tmp_path / "bin"
    monkeypatch.setenv("USERNAME", "sam")
    with (
        patch.object(windows.BaseInstaller, "download_ffmpeg_binary"),
        patch.object(windows.subprocess, "run") as run,
    ):
        run.return_value = MagicMock(returncode=0)
        installer.download_ffmpeg_binary()
    args = run.call_args.args[0]
    assert args == [
        "icacls",
        str(tmp_path / "bin"),
        "/grant",
        "sam:(OI)(CI)M",
    ]


def test_macos_hands_bin_to_the_user(tmp_path):
    macos = _load("macos")
    installer = object.__new__(macos.MacOSInstaller)
    installer.bin_dir = tmp_path / "bin"
    with (
        patch.object(macos.BaseInstaller, "download_ffmpeg_binary"),
        patch.object(macos.MacOSInstaller, "_chown_to_user") as chown,
    ):
        installer.download_ffmpeg_binary()
    chown.assert_called_once_with(tmp_path / "bin")
