"""Save or load a named state of the demo: the Trailarr data and the media extras.

Run from scripts/showcase:
    python3 state.py save ready   # keep the current state as "ready"
    python3 state.py load fresh   # go back to the "fresh" state

The media extras are every file in the media folder that is not a placeholder
(trailers, season trailers, and the like). The "fresh" state has none.
Loading a state stops Trailarr, swaps the data, starts Trailarr again and asks
Plex to scan its libraries.
"""

import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / ".data"
MEDIA = DATA / "media"
PLACEHOLDER_SIZE = (DATA / "placeholder.mkv").stat().st_size


def extras() -> list[Path]:
    return [p for p in MEDIA.rglob("*") if p.is_file() and p.stat().st_size != PLACEHOLDER_SIZE]


def compose(*args: str) -> None:
    subprocess.run(["docker", "compose", *args], cwd=HERE, check=True, capture_output=True,
                   env={"PWD": str(HERE), "PATH": "/usr/bin:/usr/local/bin:/bin"})


def wait_ready() -> None:
    for _ in range(90):
        try:
            urllib.request.urlopen("http://localhost:7891/", timeout=2)  # nosec B310  # fixed localhost URL
            return
        except OSError:
            time.sleep(1)
    sys.exit("Trailarr did not start in 90 seconds.")


def save(name: str) -> None:
    compose("stop", "trailarr")
    target = DATA / f"state-{name}"
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(DATA / "trailarr", target / "trailarr", symlinks=True)
    for f in extras():
        dest = target / "extras" / f.relative_to(MEDIA)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest)
    compose("start", "trailarr")
    wait_ready()
    print(f"Saved the state '{name}' ({len(extras())} media extras).")


def load(name: str) -> None:
    source = DATA / f"state-{name}"
    if not source.exists():
        sys.exit(f"There is no saved state '{name}'.")
    compose("stop", "trailarr")
    for f in extras():
        f.unlink()
    for d in sorted((p for p in MEDIA.rglob("*") if p.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    if (source / "extras").exists():
        shutil.copytree(source / "extras", MEDIA, dirs_exist_ok=True)
    shutil.rmtree(DATA / "trailarr")
    shutil.copytree(source / "trailarr", DATA / "trailarr", symlinks=True)
    compose("start", "trailarr")
    for section in (1, 2):
        urllib.request.urlopen(f"http://localhost:32400/library/sections/{section}/refresh?force=1")  # nosec B310  # fixed localhost URL
    wait_ready()
    print(f"Loaded the state '{name}' ({len(extras())} media extras).")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("save", "load"):
        sys.exit(__doc__)
    {"save": save, "load": load}[sys.argv[1]](sys.argv[2])
