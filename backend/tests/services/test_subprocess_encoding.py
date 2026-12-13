"""Subprocess output is read as UTF-8, whatever the system code page is.

With ``text=True``, Python decodes a child's output with the locale code
page. On Windows that is cp1252 (or another ANSI page), and Trailarr runs
there without UTF-8 mode, because UTF-8 mode is set when Python starts.
ffprobe writes its JSON in UTF-8. A video title with a byte that cp1252
does not define (for example "Ł" is C5 81) makes the decode fail. On
Windows the decode runs in a reader thread, so the error is lost and
``stdout`` is None: "the JSON object must be str, bytes or bytearray,
not NoneType".
"""

import ast
import json
import shutil
import subprocess
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
FILES = [
    BACKEND_DIR / "services" / "trailers" / "video_analysis.py",
    BACKEND_DIR / "services" / "trailers" / "video_v2.py",
    BACKEND_DIR / "services" / "ffmpeg_manager.py",
]


def _subprocess_calls(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else None
        if name in ("run", "run_subprocess", "check_output", "Popen"):
            yield node


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_text_mode_subprocess(path):
    """No call uses text=True, which decodes with the system code page."""
    for call in _subprocess_calls(path):
        keys = {kw.arg: kw.value for kw in call.keywords}
        text = keys.get("text") or keys.get("universal_newlines")
        assert not (
            isinstance(text, ast.Constant) and text.value is True
        ), f"{path.name}:{call.lineno} uses text=True"
        enc = keys.get("encoding")
        if enc is not None:
            assert isinstance(enc, ast.Constant) and enc.value == "utf-8"
            err = keys.get("errors")
            assert isinstance(err, ast.Constant) and err.value == "replace"


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are not installed",
)
def test_get_media_info_reads_non_cp1252_title(tmp_path, monkeypatch):
    """A title with bytes cp1252 can't decode still gives video info."""
    from services.trailers import video_analysis

    title = "Łódź — 東京 Trailer"
    with pytest.raises(UnicodeDecodeError):
        title.encode("utf-8").decode("cp1252")

    out = tmp_path / "t.mkv"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=64x36:rate=10:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=1",
            "-metadata",
            f"title={title}",
            "-shortest",
            str(out),
        ],
        check=True,
    )
    monkeypatch.setattr(
        video_analysis.app_settings, "ffprobe_path", shutil.which("ffprobe")
    )
    info = video_analysis.get_media_info(str(out))
    assert info is not None
    assert info.title == title
    json.dumps(info.title)
