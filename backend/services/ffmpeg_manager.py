"""Keep ffmpeg and ffprobe up to date on a direct install.

The Docker image ships ffmpeg, and a new image brings a new ffmpeg. A direct
install (the installer, or the self-install guide) puts ffmpeg into the
`bin` folder of the install folder. This module:

- downloads ffmpeg and ffprobe into that folder when they are missing, and
- replaces them when a newer build is published.

It changes only the copies that Trailarr manages. When FFMPEG_PATH points to
an ffmpeg in another folder, or the system PATH has one, that ffmpeg belongs
to the user and Trailarr does not touch it.

The builds are the same ones that the installer downloads:

- Linux and Windows (x86_64 and arm64): yt-dlp/FFmpeg-Builds. Each download
  is checked against `checksums.sha256` of the release.
- macOS (Intel and Apple silicon): the release builds of
  ffmpeg.martin-riedl.de. Each download is checked against the `.sha256`
  file next to it.

When the install folder is not writable for the user that runs Trailarr
(an older Windows or macOS install), Trailarr uses `bin` in APP_DATA_DIR.
"""

import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import tarfile
import threading
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from app_logger import ModuleLogger
from config.settings import APP_DATA_DIR, app_settings
from services.trailers.inflight import download_slot

logger = ModuleLogger("FFmpegManager")

# backend/services/ffmpeg_manager.py -> the install folder
INSTALL_DIR = Path(__file__).resolve().parents[2]
INSTALL_BIN_DIR = INSTALL_DIR / "bin"
DATA_BIN_DIR = Path(APP_DATA_DIR) / "bin"
STATE_FILE_NAME = "ffmpeg-build.json"
TOOLS = ("ffmpeg", "ffprobe")

_GITHUB = "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/"
_GITHUB_CHECKSUMS = _GITHUB + "checksums.sha256"
_GITHUB_ASSETS = {
    "linux-x86_64": "ffmpeg-master-latest-linux64-gpl.tar.xz",
    "linux-aarch64": "ffmpeg-master-latest-linuxarm64-gpl.tar.xz",
    "windows-x86_64": "ffmpeg-master-latest-win64-gpl.zip",
    "windows-aarch64": "ffmpeg-master-latest-winarm64-gpl.zip",
}
_MACOS = "https://ffmpeg.martin-riedl.de/redirect/latest/macos/{arch}/release/{tool}.zip"
_MACOS_ARCH = {"darwin-x86_64": "amd64", "darwin-aarch64": "arm64"}

HTTP_TIMEOUT = 60  # seconds for one network read
VERSION_TIMEOUT = 30  # seconds for "ffmpeg -version"
_CHUNK = 1024 * 1024


class FFmpegUpdateError(Exception):
    """A download, a check or the install of a new build failed."""


@dataclass
class Build:
    """One published build of ffmpeg and ffprobe."""

    id: str
    # (url, sha256) for each file to download. One archive holds both tools
    # on Linux and Windows; macOS has one zip for each tool.
    files: list[tuple[str, str]] = field(default_factory=list)


# ---------------------------------------------------------------- platform


def is_docker() -> bool:
    """True in the Docker image. The same check as `server_platform`."""
    return os.path.exists("/.dockerenv")


def platform_key() -> str | None:
    """The platform as "<system>-<machine>", or None when no build exists
    for it."""
    system = platform.system().lower()
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        machine = "aarch64"
    if machine in ("amd64", "x64"):
        machine = "x86_64"
    key = f"{system}-{machine}"
    if key in _GITHUB_ASSETS or key in _MACOS_ARCH:
        return key
    return None


def _exe(tool: str) -> str:
    return f"{tool}.exe" if platform.system() == "Windows" else tool


def _writable(folder: Path) -> bool:
    """True when this process can create files in `folder`. When `folder`
    does not exist yet, its nearest existing parent must be writable. The
    check creates no folder."""
    target = folder
    while not target.exists():
        if target.parent == target:
            return False
        target = target.parent
    if not target.is_dir():
        return False
    try:
        probe = target / ".trailarr-write-test"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def bin_dir() -> Path:
    """The folder for the managed ffmpeg: `bin` in the install folder, or
    `bin` in APP_DATA_DIR when the install folder is not writable."""
    if _writable(INSTALL_BIN_DIR):
        return INSTALL_BIN_DIR
    return DATA_BIN_DIR


def managed_paths(folder: Path | None = None) -> dict[str, Path]:
    """The paths of the managed ffmpeg and ffprobe."""
    folder = folder or bin_dir()
    return {tool: folder / _exe(tool) for tool in TOOLS}


def _in_managed_dir(path: str) -> bool:
    """True when `path` is a file in one of the managed folders."""
    found = shutil.which(path) or path
    try:
        parent = Path(found).resolve().parent
    except OSError:
        return False
    return parent in (INSTALL_BIN_DIR.resolve(), DATA_BIN_DIR.resolve())


def is_managed() -> bool:
    """True when Trailarr manages ffmpeg on this install.

    That is a direct install on a platform that has a build, where
    FFMPEG_PATH points into a managed folder, or where no ffmpeg exists at
    FFMPEG_PATH or on the system PATH.
    """
    if is_docker() or platform_key() is None:
        return False
    configured = app_settings.ffmpeg_path
    if _in_managed_dir(configured):
        return True
    return shutil.which(configured) is None and shutil.which("ffmpeg") is None


def installed_dir() -> Path | None:
    """The managed folder that has both ffmpeg and ffprobe, or None.

    The folder for new builds (`bin_dir()`) comes first. When the install
    folder is read-only, `bin_dir()` is `bin` in APP_DATA_DIR, which is
    empty until the first update, while the ffmpeg that the installer put
    into the install folder still works. That ffmpeg stays in use until a
    new build is installed and checked.
    """
    for folder in dict.fromkeys((bin_dir(), INSTALL_BIN_DIR, DATA_BIN_DIR)):
        if all(path.exists() for path in managed_paths(folder).values()):
            return folder
    return None


def use_managed_paths(folder: Path) -> dict[str, Path]:
    """Point FFMPEG_PATH and FFPROBE_PATH at the copies in `folder` for
    this process. The .env file does not change."""
    paths = managed_paths(folder)
    os.environ["FFMPEG_PATH"] = str(paths["ffmpeg"])
    os.environ["FFPROBE_PATH"] = str(paths["ffprobe"])
    return paths


# ----------------------------------------------------------------- network


def _open(url: str, method: str = "GET"):
    request = urllib.request.Request(
        url,
        method=method,
        headers={"User-Agent": f"Trailarr/{app_settings.version}"},
    )
    return urllib.request.urlopen(request, timeout=HTTP_TIMEOUT)  # noqa: S310


def _fetch_text(url: str) -> str:
    with _open(url) as response:
        return response.read().decode("utf-8", errors="replace")


def _final_url(url: str) -> str:
    """The address that a redirect URL leads to."""
    with _open(url, method="HEAD") as response:
        return response.geturl()


def parse_checksums(text: str) -> dict[str, str]:
    """Read a `sha256sum` file: "<hash>  <name>" or "<hash> *<name>"."""
    result: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) != 2 or len(parts[0]) != 64:
            continue
        name = parts[1].strip().lstrip("*")
        result[Path(name).name] = parts[0].lower()
    return result


def resolve_build(key: str) -> Build:
    """Find the latest build for the platform `key`.

    Raises:
        FFmpegUpdateError: When the build or its checksum is not available.
    """
    try:
        if key in _GITHUB_ASSETS:
            asset = _GITHUB_ASSETS[key]
            sums = parse_checksums(_fetch_text(_GITHUB_CHECKSUMS))
            sha = sums.get(asset)
            if not sha:
                raise FFmpegUpdateError(
                    f"The release has no checksum for '{asset}'."
                )
            return Build(id=sha, files=[(_GITHUB + asset, sha)])
        arch = _MACOS_ARCH[key]
        files: list[tuple[str, str]] = []
        for tool in TOOLS:
            final = _final_url(_MACOS.format(arch=arch, tool=tool))
            sha = _fetch_text(final + ".sha256").split()[0].lower()
            if len(sha) != 64:
                raise FFmpegUpdateError(
                    f"The download site has no checksum for '{final}'."
                )
            files.append((final, sha))
        return Build(id="|".join(url for url, _ in files), files=files)
    except FFmpegUpdateError:
        raise
    except Exception as e:
        raise FFmpegUpdateError(
            f"Trailarr could not read the latest ffmpeg build: {e}"
        ) from e


def _download(
    url: str,
    sha256: str,
    dest: Path,
    stop_event: threading.Event | None,
) -> None:
    """Download `url` into the file `dest` and check it against `sha256`.
    The file is written in parts, so a large archive does not fill the
    memory."""
    digest = hashlib.sha256()
    with _open(url) as response, open(dest, "wb") as out:
        while True:
            if stop_event is not None and stop_event.is_set():
                raise FFmpegUpdateError("The task was stopped.")
            chunk = response.read(_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
            out.write(chunk)
    if digest.hexdigest() != sha256:
        raise FFmpegUpdateError(
            f"The download of '{url}' does not match its checksum."
        )


# ------------------------------------------------------------------ install


def extract_tools(
    archive: Path, name: str, wanted: tuple[str, ...], out_dir: Path
) -> dict[str, Path]:
    """Take the tools in `wanted` out of a .tar.xz or .zip archive into
    `out_dir`, as "<tool>.new" files. The folder inside the archive does
    not matter.

    Returns:
        dict[str, Path]: The new file of each tool.
    """
    names = {f"{tool}.exe": tool for tool in wanted}
    names.update({tool: tool for tool in wanted})
    found: dict[str, Path] = {}

    def _write(tool: str, source) -> None:
        target = out_dir / (_exe(tool) + ".new")
        with open(target, "wb") as out:
            shutil.copyfileobj(source, out, _CHUNK)
        found[tool] = target

    try:
        _extract(archive, name, names, _write)
    except BaseException as e:
        # A damaged archive can stop the extract part way. Remove the
        # .new files, also one that is only partly written.
        for tool in wanted:
            (out_dir / (_exe(tool) + ".new")).unlink(missing_ok=True)
        if isinstance(e, Exception) and not isinstance(e, FFmpegUpdateError):
            raise FFmpegUpdateError(
                f"Trailarr could not extract '{name}': {e}"
            ) from e
        raise
    missing = [tool for tool in wanted if tool not in found]
    if missing:
        for path in found.values():
            path.unlink(missing_ok=True)
        raise FFmpegUpdateError(f"The download has no {', '.join(missing)}.")
    return found


def _extract(archive: Path, name: str, names: dict[str, str], write) -> None:
    """Call `write(tool, file)` for each file in the archive whose name is
    in `names`."""
    if name.endswith(".tar.xz"):
        # "r|xz" reads the archive once, in order, with little memory.
        with tarfile.open(archive, mode="r|xz") as tf:
            for member in tf:
                tool = names.get(Path(member.name).name)
                if tool and member.isfile():
                    extracted = tf.extractfile(member)
                    if extracted:
                        with extracted:
                            write(tool, extracted)
    else:
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                tool = names.get(Path(info.filename).name)
                if tool and not info.is_dir():
                    with zf.open(info) as source:
                        write(tool, source)


def _version_line(path: Path) -> str | None:
    """The version of the tool, such as "ffmpeg version 7.1", or None when
    it does not run."""
    try:
        result = subprocess.run(
            [str(path), "-version"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=VERSION_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or not result.stdout:
        return None
    # "ffmpeg version N-1234-g56789 Copyright ..." -> the first 3 words
    return " ".join(result.stdout.split()[:3])


def read_state(folder: Path) -> dict:
    try:
        return json.loads((folder / STATE_FILE_NAME).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _write_state(folder: Path, build: Build, version: str) -> None:
    state = {
        "build": build.id,
        "version": version,
        "installed_at": datetime.now(timezone.utc).isoformat(),
    }
    (folder / STATE_FILE_NAME).write_text(json.dumps(state), "utf-8")


def install_build(
    build: Build, folder: Path, stop_event: threading.Event | None = None
) -> str:
    """Download `build`, check it and put it into `folder`.

    The new files are checked first: the checksum, then "-version". Only
    then do they replace the old ones, while no download runs. If a
    replace fails, the old files come back.

    Returns:
        str: The version of the new ffmpeg, such as "ffmpeg version 7.1".
    Raises:
        FFmpegUpdateError: When a step fails. The old files stay.
    """
    folder.mkdir(parents=True, exist_ok=True)
    staged: dict[str, Path] = {}
    try:
        for url, sha in build.files:
            name = url.rsplit("/", 1)[-1].split("?", 1)[0]
            wanted = tuple(t for t in TOOLS if t not in staged)
            if len(build.files) > 1:
                wanted = tuple(t for t in wanted if name.startswith(t))
            archive = folder / f".download-{name}"
            try:
                _download(url, sha, archive, stop_event)
                staged.update(extract_tools(archive, name, wanted, folder))
            finally:
                archive.unlink(missing_ok=True)
        for path in staged.values():
            if platform.system() != "Windows":
                path.chmod(
                    path.stat().st_mode
                    | stat.S_IXUSR
                    | stat.S_IXGRP
                    | stat.S_IXOTH
                )
        versions = {tool: _version_line(path) for tool, path in staged.items()}
        broken = [tool for tool, line in versions.items() if not line]
        if broken:
            raise FFmpegUpdateError(
                f"The new {', '.join(broken)} does not start on this computer."
            )

        with download_slot.hold(stop_event) as has_slot:
            if not has_slot:
                raise FFmpegUpdateError("The task was stopped.")
            _swap(staged, folder)
    finally:
        for path in staged.values():
            path.unlink(missing_ok=True)

    version = versions["ffmpeg"] or ""
    _write_state(folder, build, version)
    return version


def _swap(staged: dict[str, Path], folder: Path) -> None:
    """Put the staged files in place of the old ones. A running program
    can be renamed on every system (also on Windows), so the old file moves
    to ".old" first."""
    moved: list[tuple[Path, Path]] = []
    placed: list[Path] = []
    try:
        for tool, new in staged.items():
            target = folder / _exe(tool)
            old = folder / (_exe(tool) + ".old")
            if target.exists():
                old.unlink(missing_ok=True)
                os.replace(target, old)
                moved.append((target, old))
            os.replace(new, target)
            placed.append(target)
    except OSError as e:
        for target in placed:
            target.unlink(missing_ok=True)
        for target, old in moved:
            os.replace(old, target)
        raise FFmpegUpdateError(
            f"Trailarr could not replace ffmpeg in '{folder}': {e}"
        ) from e
    for _, old in moved:
        try:
            old.unlink()
        except OSError:
            # Windows keeps a running program locked. The next update
            # removes it.
            pass


# --------------------------------------------------------------------- task


def ffmpeg_missing() -> bool:
    """True when Trailarr manages ffmpeg here and no managed folder has
    both ffmpeg and ffprobe."""
    return is_managed() and installed_dir() is None


def update_ffmpeg(stop_event: threading.Event | None = None) -> bool:
    """Install ffmpeg when it is missing, or update it when a newer build
    is published. Does nothing when Trailarr does not manage ffmpeg here.

    The ffmpeg in use does not change until the new build is installed
    and checked. When a step fails, it stays in use.

    Returns:
        bool: True when a new build was installed.
    """
    if not is_managed():
        logger.debug(
            "Trailarr does not manage ffmpeg here (Docker, or an ffmpeg"
            " that you installed)."
        )
        return False
    key = platform_key()
    assert key is not None  # is_managed() checks it
    folder = bin_dir()
    present = all(path.exists() for path in managed_paths(folder).values())
    try:
        build = resolve_build(key)
        if present and read_state(folder).get("build") == build.id:
            logger.info("Trailarr has the latest ffmpeg build.")
            use_managed_paths(folder)
            return False
        logger.info(
            f"Trailarr downloads the latest ffmpeg build into '{folder}'."
            if not present
            else f"Trailarr updates ffmpeg in '{folder}'."
        )
        version = install_build(build, folder, stop_event)
    except FFmpegUpdateError as e:
        current = installed_dir()
        if current is not None:
            logger.error(
                f"Trailarr could not update ffmpeg: {e} Trailarr keeps"
                f" using the ffmpeg in '{current}'."
            )
        else:
            logger.error(f"Trailarr could not download ffmpeg: {e}")
        return False
    use_managed_paths(folder)
    logger.info(f"Trailarr installed {version or 'ffmpeg'} in '{folder}'.")
    return True
