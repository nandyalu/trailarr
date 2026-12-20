"""Trailarr manages ffmpeg on a direct install: it downloads ffmpeg when it
is missing and replaces it when a newer build is published."""

import hashlib
import io
import json
import os
import sys
import tarfile
import zipfile
from unittest.mock import patch

import pytest

from services import ffmpeg_manager
from services.ffmpeg_manager import (
    Build,
    FFmpegUpdateError,
    extract_tools,
    install_build,
    parse_checksums,
    resolve_build,
    update_ffmpeg,
)

posix_only = pytest.mark.skipif(
    sys.platform == "win32", reason="the fake tools are shell scripts"
)


def _script(version: str) -> bytes:
    """A stand-in for ffmpeg: prints a version line, as `-version` does."""
    return f"#!/bin/sh\necho 'ffmpeg version {version} Copyright'\n".encode()


def _tar_xz(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:xz") as tf:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755
            tf.addfile(info, io.BytesIO(data))
    return out.getvalue()


def _zip(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return out.getvalue()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """Managed folders in tmp_path, a Linux x86_64 direct install."""
    install_bin = tmp_path / "install" / "bin"
    data_bin = tmp_path / "data" / "bin"
    install_bin.parent.mkdir()
    data_bin.parent.mkdir()
    monkeypatch.setattr(ffmpeg_manager, "INSTALL_BIN_DIR", install_bin)
    monkeypatch.setattr(ffmpeg_manager, "DATA_BIN_DIR", data_bin)
    monkeypatch.setattr(ffmpeg_manager, "is_docker", lambda: False)
    monkeypatch.setattr(ffmpeg_manager.platform, "system", lambda: "Linux")
    monkeypatch.setattr(ffmpeg_manager.platform, "machine", lambda: "x86_64")
    return install_bin, data_bin


class _FakeResponse(io.BytesIO):
    def __init__(self, data: bytes, url: str):
        super().__init__(data)
        self._url = url

    def geturl(self) -> str:
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _serve(files: dict[str, bytes], redirects: dict[str, str] | None = None):
    """Patch the network: `files` maps a URL to its content."""
    redirects = redirects or {}

    def fake_open(url: str, method: str = "GET"):
        if url in redirects:
            return _FakeResponse(b"", redirects[url])
        if url not in files:
            raise OSError(f"404 for {url}")
        return _FakeResponse(files[url], url)

    return patch.object(ffmpeg_manager, "_open", side_effect=fake_open)


class TestPlatform:
    @pytest.mark.parametrize(
        "system, machine, key",
        [
            ("Linux", "x86_64", "linux-x86_64"),
            ("Linux", "aarch64", "linux-aarch64"),
            ("Windows", "AMD64", "windows-x86_64"),
            ("Windows", "ARM64", "windows-aarch64"),
            ("Darwin", "x86_64", "darwin-x86_64"),
            ("Darwin", "arm64", "darwin-aarch64"),
            ("Linux", "armv7l", None),
            ("FreeBSD", "amd64", None),
        ],
    )
    def test_platform_key(self, monkeypatch, system, machine, key):
        monkeypatch.setattr(ffmpeg_manager.platform, "system", lambda: system)
        monkeypatch.setattr(
            ffmpeg_manager.platform, "machine", lambda: machine
        )
        assert ffmpeg_manager.platform_key() == key

    def test_windows_tools_end_in_exe(self, monkeypatch, tmp_path):
        monkeypatch.setattr(
            ffmpeg_manager.platform, "system", lambda: "Windows"
        )
        paths = ffmpeg_manager.managed_paths(tmp_path)
        assert paths["ffmpeg"].name == "ffmpeg.exe"
        assert paths["ffprobe"].name == "ffprobe.exe"


class TestIsManaged:
    def test_not_in_docker(self, folders, monkeypatch):
        monkeypatch.setattr(ffmpeg_manager, "is_docker", lambda: True)
        assert ffmpeg_manager.is_managed() is False

    def test_not_on_a_platform_without_a_build(self, folders, monkeypatch):
        monkeypatch.setattr(
            ffmpeg_manager.platform, "machine", lambda: "armv7l"
        )
        assert ffmpeg_manager.is_managed() is False

    def test_an_ffmpeg_in_the_install_folder_is_managed(
        self, folders, monkeypatch
    ):
        install_bin, _ = folders
        install_bin.mkdir()
        (install_bin / "ffmpeg").write_bytes(b"")
        monkeypatch.setenv("FFMPEG_PATH", str(install_bin / "ffmpeg"))
        assert ffmpeg_manager.is_managed() is True

    def test_an_ffmpeg_that_the_user_installed_is_not_managed(
        self, folders, monkeypatch
    ):
        monkeypatch.setenv("FFMPEG_PATH", "/usr/bin/ffmpeg")
        with patch.object(
            ffmpeg_manager.shutil, "which", return_value="/usr/bin/ffmpeg"
        ):
            assert ffmpeg_manager.is_managed() is False

    def test_no_ffmpeg_anywhere_is_managed(self, folders, monkeypatch):
        monkeypatch.setenv("FFMPEG_PATH", "/usr/local/bin/ffmpeg")
        with patch.object(ffmpeg_manager.shutil, "which", return_value=None):
            assert ffmpeg_manager.is_managed() is True


class TestBinDir:
    def test_the_install_folder_when_writable(self, folders):
        install_bin, _ = folders
        assert ffmpeg_manager.bin_dir() == install_bin
        # The check creates no folder.
        assert not install_bin.exists()

    def test_app_data_when_the_install_folder_is_read_only(
        self, folders, monkeypatch
    ):
        _, data_bin = folders
        monkeypatch.setattr(ffmpeg_manager, "_writable", lambda f: False)
        assert ffmpeg_manager.bin_dir() == data_bin


class TestResolveBuild:
    def test_parse_checksums(self):
        sha = "a" * 64
        text = f"{sha}  ffmpeg-a.zip\n{'b' * 64} *dir/ffmpeg-b.tar.xz\nbad\n"
        assert parse_checksums(text) == {
            "ffmpeg-a.zip": sha,
            "ffmpeg-b.tar.xz": "b" * 64,
        }

    def test_linux_uses_the_release_checksums(self):
        sha = "c" * 64
        asset = "ffmpeg-master-latest-linux64-gpl.tar.xz"
        sums = f"{'d' * 64}  other.zip\n{sha}  {asset}\n".encode()
        with _serve({ffmpeg_manager._GITHUB_CHECKSUMS: sums}):
            build = resolve_build("linux-x86_64")
        assert build.id == sha
        assert build.files == [(ffmpeg_manager._GITHUB + asset, sha)]

    def test_a_release_without_the_checksum_fails(self):
        with _serve({ffmpeg_manager._GITHUB_CHECKSUMS: b""}):
            with pytest.raises(FFmpegUpdateError):
                resolve_build("windows-x86_64")

    def test_macos_follows_the_redirect_to_the_versioned_file(self):
        base = "https://ffmpeg.martin-riedl.de/download/macos/arm64/1_9.1"
        redirects = {
            ffmpeg_manager._MACOS.format(
                arch="arm64", tool=t
            ): f"{base}/{t}.zip"
            for t in ("ffmpeg", "ffprobe")
        }
        files = {
            f"{base}/ffmpeg.zip.sha256": ("e" * 64 + "  ffmpeg.zip").encode(),
            f"{base}/ffprobe.zip.sha256": ("f" * 64).encode(),
        }
        with _serve(files, redirects):
            build = resolve_build("darwin-aarch64")
        assert build.files == [
            (f"{base}/ffmpeg.zip", "e" * 64),
            (f"{base}/ffprobe.zip", "f" * 64),
        ]
        # A new release has a new folder, so a new id.
        assert "1_9.1" in build.id

    def test_a_network_error_is_an_update_error(self):
        with _serve({}):
            with pytest.raises(FFmpegUpdateError):
                resolve_build("linux-aarch64")


class TestExtractTools:
    @staticmethod
    def _extract(tmp_path, archive: bytes, name: str):
        path = tmp_path / name
        path.write_bytes(archive)
        found = extract_tools(path, name, ("ffmpeg", "ffprobe"), tmp_path)
        return {tool: p.read_bytes() for tool, p in found.items()}

    def test_from_a_tar_xz_in_a_folder(self, tmp_path):
        archive = _tar_xz(
            {
                "ffmpeg-x/bin/ffmpeg": b"1",
                "ffmpeg-x/bin/ffprobe": b"2",
                "ffmpeg-x/bin/ffplay": b"3",
            }
        )
        found = self._extract(tmp_path, archive, "a.tar.xz")
        assert found == {"ffmpeg": b"1", "ffprobe": b"2"}

    def test_from_a_windows_zip(self, tmp_path):
        archive = _zip(
            {"ffmpeg-x/bin/ffmpeg.exe": b"1", "ffmpeg-x/bin/ffprobe.exe": b"2"}
        )
        found = self._extract(tmp_path, archive, "a.zip")
        assert found == {"ffmpeg": b"1", "ffprobe": b"2"}

    def test_a_missing_tool_fails_and_leaves_no_file(self, tmp_path):
        archive = _zip({"bin/ffmpeg": b"1"})
        with pytest.raises(FFmpegUpdateError, match="ffprobe"):
            self._extract(tmp_path, archive, "a.zip")
        assert not list(tmp_path.glob("*.new"))

    @pytest.mark.parametrize("name", ["b.tar.xz", "b.zip"])
    def test_a_damaged_archive_leaves_no_new_file(self, tmp_path, name):
        big = os.urandom(300_000)
        files = {"x/bin/ffmpeg": big, "x/bin/ffprobe": big}
        data = _tar_xz(files) if name.endswith("xz") else _zip(files)
        # Cut the archive in the middle of the second file.
        archive = tmp_path / name
        archive.write_bytes(data[: int(len(data) * 0.8)])
        with pytest.raises(FFmpegUpdateError):
            extract_tools(archive, name, ("ffmpeg", "ffprobe"), tmp_path)
        assert not list(tmp_path.glob("*.new"))


@posix_only
class TestInstallBuild:
    def _build(self, version: str) -> tuple[Build, dict[str, bytes]]:
        archive = _tar_xz(
            {
                "x/bin/ffmpeg": _script(version),
                "x/bin/ffprobe": _script(version),
            }
        )
        url = "https://example.test/ffmpeg.tar.xz"
        return Build(id=version, files=[(url, _sha(archive))]), {url: archive}

    def test_installs_and_records_the_build(self, folders):
        install_bin, _ = folders
        build, files = self._build("7.1")
        with _serve(files):
            version = install_build(build, install_bin)
        assert version.startswith("ffmpeg version 7.1")
        assert os.access(install_bin / "ffmpeg", os.X_OK)
        assert os.access(install_bin / "ffprobe", os.X_OK)
        state = json.loads((install_bin / "ffmpeg-build.json").read_text())
        assert state["build"] == "7.1"
        assert not list(install_bin.glob("*.new"))
        assert not list(install_bin.glob("*.old"))
        assert not list(install_bin.glob(".download-*"))

    def test_replaces_an_older_build(self, folders):
        install_bin, _ = folders
        old, files = self._build("6.0")
        with _serve(files):
            install_build(old, install_bin)
        new, files = self._build("7.1")
        with _serve(files):
            install_build(new, install_bin)
        assert b"7.1" in (install_bin / "ffmpeg").read_bytes()

    def test_a_wrong_checksum_keeps_the_old_build(self, folders):
        install_bin, _ = folders
        old, files = self._build("6.0")
        with _serve(files):
            install_build(old, install_bin)
        bad, files = self._build("7.1")
        bad.files = [(bad.files[0][0], "0" * 64)]
        with _serve(files):
            with pytest.raises(FFmpegUpdateError, match="checksum"):
                install_build(bad, install_bin)
        assert b"6.0" in (install_bin / "ffmpeg").read_bytes()

    def test_a_build_that_does_not_start_keeps_the_old_build(self, folders):
        install_bin, _ = folders
        old, files = self._build("6.0")
        with _serve(files):
            install_build(old, install_bin)
        archive = _tar_xz(
            {"x/bin/ffmpeg": b"\x00not a program", "x/bin/ffprobe": b"\x00"}
        )
        url = "https://example.test/broken.tar.xz"
        broken = Build(id="broken", files=[(url, _sha(archive))])
        with _serve({url: archive}):
            with pytest.raises(FFmpegUpdateError, match="does not start"):
                install_build(broken, install_bin)
        assert b"6.0" in (install_bin / "ffmpeg").read_bytes()
        assert not list(install_bin.glob("*.new"))

    def test_a_failed_replace_puts_the_old_files_back(
        self, folders, monkeypatch
    ):
        install_bin, _ = folders
        old, files = self._build("6.0")
        with _serve(files):
            install_build(old, install_bin)
        new, files = self._build("7.1")
        real_replace = os.replace

        def failing_replace(src, dst):
            if str(src).endswith("ffprobe.new"):
                raise PermissionError("in use")
            real_replace(src, dst)

        monkeypatch.setattr(ffmpeg_manager.os, "replace", failing_replace)
        with _serve(files):
            with pytest.raises(FFmpegUpdateError, match="could not replace"):
                install_build(new, install_bin)
        assert b"6.0" in (install_bin / "ffmpeg").read_bytes()
        assert b"6.0" in (install_bin / "ffprobe").read_bytes()

    def test_macos_has_one_zip_for_each_tool(self, folders):
        install_bin, _ = folders
        ffmpeg_zip = _zip({"ffmpeg": _script("8.0")})
        ffprobe_zip = _zip({"ffprobe": _script("8.0")})
        base = "https://example.test/1_8.0"
        build = Build(
            id="mac",
            files=[
                (f"{base}/ffmpeg.zip", _sha(ffmpeg_zip)),
                (f"{base}/ffprobe.zip", _sha(ffprobe_zip)),
            ],
        )
        files = {
            f"{base}/ffmpeg.zip": ffmpeg_zip,
            f"{base}/ffprobe.zip": ffprobe_zip,
        }
        with _serve(files):
            install_build(build, install_bin)
        assert (install_bin / "ffprobe").exists()

    def test_a_stop_during_the_download_changes_nothing(self, folders):
        import threading

        install_bin, _ = folders
        build, files = self._build("7.1")
        stop = threading.Event()
        stop.set()
        with _serve(files):
            with pytest.raises(FFmpegUpdateError, match="stopped"):
                install_build(build, install_bin, stop)
        assert not (install_bin / "ffmpeg").exists()


@posix_only
class TestInstalledDir:
    def _tools(self, folder):
        folder.mkdir(exist_ok=True)
        for tool in ("ffmpeg", "ffprobe"):
            (folder / tool).write_bytes(b"")

    def test_none_when_no_folder_has_both_tools(self, folders):
        install_bin, _ = folders
        install_bin.mkdir()
        (install_bin / "ffmpeg").write_bytes(b"")
        assert ffmpeg_manager.installed_dir() is None

    def test_the_folder_for_new_builds_comes_first(self, folders, monkeypatch):
        install_bin, data_bin = folders
        self._tools(install_bin)
        self._tools(data_bin)
        monkeypatch.setattr(
            ffmpeg_manager, "_writable", lambda f: f == data_bin
        )
        assert ffmpeg_manager.installed_dir() == data_bin

    def test_the_install_folder_when_app_data_is_still_empty(
        self, folders, monkeypatch
    ):
        install_bin, data_bin = folders
        self._tools(install_bin)
        monkeypatch.setattr(
            ffmpeg_manager, "_writable", lambda f: f == data_bin
        )
        assert ffmpeg_manager.bin_dir() == data_bin
        assert ffmpeg_manager.installed_dir() == install_bin


class TestUpdateFfmpeg:
    @pytest.fixture
    def managed(self, folders, monkeypatch):
        monkeypatch.setattr(ffmpeg_manager, "is_managed", lambda: True)
        monkeypatch.delenv("FFMPEG_PATH", raising=False)
        monkeypatch.delenv("FFPROBE_PATH", raising=False)
        return folders[0]

    def _release(self, version: str) -> dict[str, bytes]:
        asset = "ffmpeg-master-latest-linux64-gpl.tar.xz"
        archive = _tar_xz(
            {
                "x/bin/ffmpeg": _script(version),
                "x/bin/ffprobe": _script(version),
            }
        )
        sums = f"{_sha(archive)}  {asset}\n".encode()
        return {
            ffmpeg_manager._GITHUB_CHECKSUMS: sums,
            ffmpeg_manager._GITHUB + asset: archive,
        }

    def test_downloads_a_missing_ffmpeg(self, managed):
        with _serve(self._release("7.1")):
            assert update_ffmpeg() is True
        assert (managed / "ffmpeg").exists()
        assert os.environ["FFMPEG_PATH"] == str(managed / "ffmpeg")
        assert os.environ["FFPROBE_PATH"] == str(managed / "ffprobe")

    def test_the_latest_build_is_not_downloaded_again(self, managed):
        with _serve(self._release("7.1")):
            update_ffmpeg()
        with (
            _serve(self._release("7.1")),
            patch.object(ffmpeg_manager, "install_build") as install,
        ):
            assert update_ffmpeg() is False
        install.assert_not_called()

    def test_a_newer_build_replaces_the_old_one(self, managed):
        with _serve(self._release("7.1")):
            update_ffmpeg()
        with _serve(self._release("7.2")):
            assert update_ffmpeg() is True
        assert b"7.2" in (managed / "ffmpeg").read_bytes()

    def test_an_ffmpeg_without_a_record_is_replaced_once(self, managed):
        """The installer does not write the record, so the first run
        replaces its copy with a build that the record can follow."""
        managed.mkdir()
        (managed / "ffmpeg").write_bytes(_script("old"))
        (managed / "ffprobe").write_bytes(_script("old"))
        with _serve(self._release("7.1")):
            assert update_ffmpeg() is True

    def test_a_failure_is_logged_and_changes_nothing(self, managed):
        with (
            _serve({}),
            patch.object(ffmpeg_manager.logger, "error") as error,
        ):
            assert update_ffmpeg() is False
        assert "could not download ffmpeg" in error.call_args[0][0]
        assert not (managed / "ffmpeg").exists()
        assert "FFMPEG_PATH" not in os.environ

    def test_a_failed_update_keeps_the_ffmpeg_in_use(self, managed):
        managed.mkdir()
        (managed / "ffmpeg").write_bytes(_script("old"))
        (managed / "ffprobe").write_bytes(_script("old"))
        os.environ["FFMPEG_PATH"] = str(managed / "ffmpeg")
        with (
            _serve({}),
            patch.object(ffmpeg_manager.logger, "error") as error,
        ):
            assert update_ffmpeg() is False
        message = error.call_args[0][0]
        assert "could not update ffmpeg" in message
        assert f"keeps using the ffmpeg in '{managed}'" in message
        assert os.environ["FFMPEG_PATH"] == str(managed / "ffmpeg")
        assert b"old" in (managed / "ffmpeg").read_bytes()

    def test_a_read_only_install_folder_keeps_its_ffmpeg_until_the_new_one_works(
        self, folders, monkeypatch
    ):
        """The review case: the installer's ffmpeg is in a read-only
        install folder, so new builds go to APP_DATA_DIR/bin. The
        installer's ffmpeg stays in use until a build is there and runs."""
        install_bin, data_bin = folders
        install_bin.mkdir()
        for tool in ("ffmpeg", "ffprobe"):
            (install_bin / tool).write_bytes(_script("installer"))
        monkeypatch.setattr(
            ffmpeg_manager, "_writable", lambda f: f == data_bin
        )
        monkeypatch.setattr(ffmpeg_manager, "is_managed", lambda: True)
        monkeypatch.setenv("FFMPEG_PATH", str(install_bin / "ffmpeg"))
        assert ffmpeg_manager.installed_dir() == install_bin
        # A failed download changes nothing.
        with _serve({}):
            assert update_ffmpeg() is False
        assert os.environ["FFMPEG_PATH"] == str(install_bin / "ffmpeg")
        assert ffmpeg_manager.installed_dir() == install_bin
        assert not (data_bin / "ffmpeg").exists()
        # A build that does not start changes nothing either.
        broken = self._release("7.1")
        asset = "ffmpeg-master-latest-linux64-gpl.tar.xz"
        bad = _tar_xz({"x/bin/ffmpeg": b"\x00", "x/bin/ffprobe": b"\x00"})
        broken[ffmpeg_manager._GITHUB + asset] = bad
        broken[ffmpeg_manager._GITHUB_CHECKSUMS] = (
            f"{_sha(bad)}  {asset}\n".encode()
        )
        with _serve(broken):
            assert update_ffmpeg() is False
        assert os.environ["FFMPEG_PATH"] == str(install_bin / "ffmpeg")
        assert ffmpeg_manager.installed_dir() == install_bin
        # A working build moves Trailarr to APP_DATA_DIR/bin.
        with _serve(self._release("7.1")):
            assert update_ffmpeg() is True
        assert os.environ["FFMPEG_PATH"] == str(data_bin / "ffmpeg")
        assert ffmpeg_manager.installed_dir() == data_bin

    def test_ffmpeg_missing(self, managed):
        assert ffmpeg_manager.ffmpeg_missing() is True
        with _serve(self._release("7.1")):
            update_ffmpeg()
        assert ffmpeg_manager.ffmpeg_missing() is False

    def test_does_nothing_when_not_managed(self, folders, monkeypatch):
        monkeypatch.setattr(ffmpeg_manager, "is_managed", lambda: False)
        with patch.object(ffmpeg_manager, "resolve_build") as resolve:
            assert update_ffmpeg() is False
        resolve.assert_not_called()


class TestSchedule:
    def test_the_task_is_scheduled_only_when_ffmpeg_is_managed(self):
        from tasks import schedules

        with patch.object(
            schedules.ffmpeg_manager, "is_managed", return_value=True
        ):
            keys = [d["task_key"] for d in schedules._build_defaults()]
        assert "ffmpeg_update" in keys
        with patch.object(
            schedules.ffmpeg_manager, "is_managed", return_value=False
        ):
            keys = [d["task_key"] for d in schedules._build_defaults()]
        assert "ffmpeg_update" not in keys
        assert "ffmpeg_update" in schedules.TASK_REGISTRY

    def test_the_first_run_comes_before_the_first_download(self):
        from tasks import schedules

        defaults = {d["task_key"]: d for d in schedules._base_defaults()}
        assert (
            schedules._FFMPEG_UPDATE_DEFAULTS["delay_seconds"]
            < defaults["download_trailers"]["delay_seconds"]
        )


class TestRetry:
    """When ffmpeg is still missing after the task, it runs again in one
    hour, not after 7 days."""

    @staticmethod
    def _run(missing: bool, waiting: list, stop: bool = False):
        import asyncio
        import threading

        from tasks import schedules

        event = threading.Event()
        if stop:
            event.set()
        with (
            patch.object(schedules.ffmpeg_manager, "update_ffmpeg"),
            patch.object(
                schedules.ffmpeg_manager,
                "ffmpeg_missing",
                return_value=missing,
            ),
            patch.object(
                schedules.scheduler, "get_all_tasks", return_value=waiting
            ) as get_all,
            patch.object(schedules.scheduler, "add_task") as add_task,
        ):
            asyncio.run(schedules._update_ffmpeg(stop_event=event))
        return add_task, get_all

    def test_a_missing_ffmpeg_tries_again_in_one_hour(self):
        from tasks import schedules

        add_task, get_all = self._run(missing=True, waiting=[])
        add_task.assert_called_once()
        kwargs = add_task.call_args.kwargs
        assert kwargs["task_name"] == schedules.FFMPEG_RETRY_NAME
        assert kwargs["delay"] == 3600.0
        assert kwargs["run_once"] is True
        assert get_all.call_args.kwargs["status"] == "active"

    def test_no_retry_when_ffmpeg_is_there(self):
        add_task, _ = self._run(missing=False, waiting=[])
        add_task.assert_not_called()

    def test_only_one_retry_waits(self):
        add_task, _ = self._run(missing=True, waiting=[object()])
        add_task.assert_not_called()

    def test_no_retry_when_the_task_was_stopped(self):
        add_task, _ = self._run(missing=True, waiting=[], stop=True)
        add_task.assert_not_called()
