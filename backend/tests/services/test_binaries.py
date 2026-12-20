"""Tests for startup binary path validation (yt-dlp/ffmpeg/ffprobe)."""

import os
from unittest.mock import patch

from services.binaries import (
    _ensure_js_runtime,
    _resolve_binary,
    validate_binary_paths,
)


class TestResolveBinary:
    def test_configured_path_valid_keeps_env_unchanged(self, monkeypatch):
        monkeypatch.delenv("YTDLP_PATH", raising=False)
        with patch(
            "services.binaries.shutil.which", return_value="/usr/bin/yt-dlp"
        ):
            _resolve_binary("yt-dlp", "YTDLP_PATH", "/usr/bin/yt-dlp")
        assert "YTDLP_PATH" not in os.environ

    def test_missing_path_falls_back_to_system_path(self, monkeypatch):
        monkeypatch.delenv("YTDLP_PATH", raising=False)

        def fake_which(cmd):
            # Configured path does not exist; bare name resolves on PATH
            return "/usr/bin/yt-dlp" if cmd == "yt-dlp" else None

        with patch("services.binaries.shutil.which", side_effect=fake_which):
            _resolve_binary("yt-dlp", "YTDLP_PATH", "/usr/local/bin/yt-dlp")
        assert os.environ["YTDLP_PATH"] == "/usr/bin/yt-dlp"

    def test_missing_everywhere_logs_error_and_keeps_env(self, monkeypatch):
        monkeypatch.delenv("YTDLP_PATH", raising=False)
        with (
            patch("services.binaries.shutil.which", return_value=None),
            patch("services.binaries.logger.error") as mock_error,
        ):
            _resolve_binary("yt-dlp", "YTDLP_PATH", "/usr/local/bin/yt-dlp")
        assert "YTDLP_PATH" not in os.environ
        assert mock_error.called
        message = mock_error.call_args[0][0]
        assert "YTDLP_PATH" in message
        assert "/usr/local/bin/yt-dlp" in message


class TestValidateBinaryPaths:
    def test_checks_all_three_tools_and_js_runtime(self):
        with (
            patch(
                "services.binaries.ffmpeg_manager.is_managed",
                return_value=False,
            ),
            patch("services.binaries._resolve_binary") as mock_resolve,
            patch("services.binaries._ensure_js_runtime") as mock_js,
        ):
            validate_binary_paths()
        tools = [call.args[0] for call in mock_resolve.call_args_list]
        assert tools == ["yt-dlp", "ffmpeg", "ffprobe"]
        assert mock_js.called

    def test_a_managed_ffmpeg_skips_the_path_search(
        self, monkeypatch, tmp_path
    ):
        """On a direct install where Trailarr manages ffmpeg, the managed
        copies are used, and only yt-dlp is looked for on the PATH."""
        monkeypatch.delenv("FFMPEG_PATH", raising=False)
        monkeypatch.delenv("FFPROBE_PATH", raising=False)
        paths = {
            "ffmpeg": tmp_path / "ffmpeg",
            "ffprobe": tmp_path / "ffprobe",
        }
        for path in paths.values():
            path.write_bytes(b"")
        with (
            patch(
                "services.binaries.ffmpeg_manager.is_managed",
                return_value=True,
            ),
            patch(
                "services.binaries.ffmpeg_manager.managed_paths",
                return_value=paths,
            ),
            patch("services.binaries._resolve_binary") as mock_resolve,
            patch("services.binaries._ensure_js_runtime"),
            patch("services.binaries.logger.warning") as mock_warning,
        ):
            validate_binary_paths()
        tools = [call.args[0] for call in mock_resolve.call_args_list]
        assert tools == ["yt-dlp"]
        assert os.environ["FFMPEG_PATH"] == str(paths["ffmpeg"])
        assert os.environ["FFPROBE_PATH"] == str(paths["ffprobe"])
        mock_warning.assert_not_called()

    def test_a_missing_managed_ffmpeg_says_the_task_downloads_it(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.delenv("FFMPEG_PATH", raising=False)
        monkeypatch.delenv("FFPROBE_PATH", raising=False)
        paths = {
            "ffmpeg": tmp_path / "ffmpeg",
            "ffprobe": tmp_path / "ffprobe",
        }
        with (
            patch(
                "services.binaries.ffmpeg_manager.is_managed",
                return_value=True,
            ),
            patch(
                "services.binaries.ffmpeg_manager.managed_paths",
                return_value=paths,
            ),
            patch("services.binaries._resolve_binary"),
            patch("services.binaries._ensure_js_runtime"),
            patch("services.binaries.logger.warning") as mock_warning,
        ):
            validate_binary_paths()
        message = mock_warning.call_args[0][0]
        assert "FFmpeg Update" in message
        assert "Downloads wait" not in message
        # No path changes until the task installs a working ffmpeg.
        assert "FFMPEG_PATH" not in os.environ
        assert "FFPROBE_PATH" not in os.environ

    def test_a_read_only_install_folder_keeps_the_installed_ffmpeg(
        self, monkeypatch, tmp_path
    ):
        """The review case: new builds go to APP_DATA_DIR/bin, which is
        still empty. The ffmpeg in the install folder stays in use."""
        from services import ffmpeg_manager

        install_bin = tmp_path / "install" / "bin"
        data_bin = tmp_path / "data" / "bin"
        install_bin.mkdir(parents=True)
        for tool in ("ffmpeg", "ffprobe"):
            (install_bin / tool).write_bytes(b"")
        monkeypatch.setattr(ffmpeg_manager, "INSTALL_BIN_DIR", install_bin)
        monkeypatch.setattr(ffmpeg_manager, "DATA_BIN_DIR", data_bin)
        monkeypatch.setattr(ffmpeg_manager, "is_managed", lambda: True)
        monkeypatch.setattr(
            ffmpeg_manager, "_writable", lambda f: f == data_bin
        )
        monkeypatch.setattr(ffmpeg_manager, "_exe", lambda tool: tool)
        monkeypatch.setenv("FFMPEG_PATH", str(install_bin / "ffmpeg"))
        monkeypatch.setenv("FFPROBE_PATH", str(install_bin / "ffprobe"))
        with (
            patch("services.binaries._resolve_binary"),
            patch("services.binaries._ensure_js_runtime"),
            patch("services.binaries.logger.warning") as mock_warning,
        ):
            validate_binary_paths()
        assert os.environ["FFMPEG_PATH"] == str(install_bin / "ffmpeg")
        assert os.environ["FFPROBE_PATH"] == str(install_bin / "ffprobe")
        mock_warning.assert_not_called()


class TestEnsureJsRuntime:
    def test_deno_on_path_is_noop(self, monkeypatch):
        monkeypatch.setenv("PATH", "/usr/bin")
        with patch(
            "services.binaries.shutil.which", return_value="/usr/bin/deno"
        ):
            _ensure_js_runtime()
        assert os.environ["PATH"] == "/usr/bin"

    def test_deno_path_setting_is_added_to_path(self, monkeypatch):
        monkeypatch.setenv("PATH", "/usr/bin")
        monkeypatch.setenv("DENO_PATH", "/opt/trailarr/bin/deno")

        def fake_which(cmd):
            # Not on PATH by name; the configured absolute path resolves
            if cmd == "/opt/trailarr/bin/deno":
                return "/opt/trailarr/bin/deno"
            return None

        with patch("services.binaries.shutil.which", side_effect=fake_which):
            _ensure_js_runtime()
        assert os.environ["PATH"].startswith("/opt/trailarr/bin" + os.pathsep)

    def test_no_runtime_anywhere_logs_warning(self, monkeypatch):
        monkeypatch.setenv("PATH", "/usr/bin")
        monkeypatch.delenv("DENO_PATH", raising=False)
        with (
            patch("services.binaries.shutil.which", return_value=None),
            patch("services.binaries.logger.warning") as mock_warn,
        ):
            _ensure_js_runtime()
        assert mock_warn.called
        assert "DENO_PATH" in mock_warn.call_args[0][0]
        assert os.environ["PATH"] == "/usr/bin"
