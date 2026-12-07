"""Turn the raw recordings into the final video.

Run from scripts/showcase after record.mjs:
    python3 render.py part-a part-b

For each part, render.py reads out/<part>.mkv and out/<part>.timeline.json:
- it finds the reveal (the end of the black start screen) with blackdetect,
- it removes each cut ... resume span,
- it puts each narration clip (out/audio/<id>.wav) where its "say" event was.
Then it joins the parts with a short fade and writes out/trailarr-showcase.mp4.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
AUDIO = OUT / "audio"
FADE = 0.4


def run(args: list[str]) -> str:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"ffmpeg failed:\n{result.stderr[-3000:]}")
    return result.stderr


def reveal_time(video: Path) -> float:
    log = run(["ffmpeg", "-hide_banner", "-t", "6", "-i", str(video),
               "-vf", "blackdetect=d=0.3:pix_th=0.05", "-an", "-f", "null", "-"])
    match = re.search(r"black_end:([\d.]+)", log)
    if not match:
        sys.exit(f"No black start screen found in {video.name}.")
    return float(match.group(1))


def keep_spans(timeline: list[dict]) -> list[tuple[float, float]]:
    """Spans of reveal time to keep: from the reveal to the end, minus the cuts."""
    spans, start = [], 0.0
    for event in timeline:
        if event["type"] == "cut":
            spans.append((start, event["t"]))
        elif event["type"] == "resume":
            start = event["t"]
        elif event["type"] == "end":
            spans.append((start, event["t"]))
    return [(a, b) for a, b in spans if b - a > 0.05]


def to_output_time(t: float, spans: list[tuple[float, float]]) -> float | None:
    """Map a reveal time to the time in the cut video. None if it was cut out."""
    passed = 0.0
    for a, b in spans:
        if a <= t <= b:
            return passed + (t - a)
        passed += b - a
    return None


def render_part(name: str) -> Path:
    video = OUT / f"{name}.mkv"
    timeline = json.loads((OUT / f"{name}.timeline.json").read_text())
    offset = reveal_time(video)
    spans = keep_spans(timeline)
    length = sum(b - a for a, b in spans)

    trims = "".join(
        f"[0:v]trim={a + offset:.3f}:{b + offset:.3f},setpts=PTS-STARTPTS[v{i}];"
        for i, (a, b) in enumerate(spans)
    )
    video_chain = f"{trims}{''.join(f'[v{i}]' for i in range(len(spans)))}concat=n={len(spans)}:v=1:a=0[vout]"

    inputs, delays = [], []
    for event in timeline:
        if event["type"] != "say":
            continue
        at = to_output_time(event["t"], spans)
        if at is None:
            print(f"{name}: the line '{event['id']}' is inside a cut. render.py leaves it out.")
            continue
        inputs += ["-i", str(AUDIO / f"{event['id']}.wav")]
        n = len(inputs) // 2
        delays.append(f"[{n}:a]aresample=48000,adelay={int(at * 1000)}:all=1[a{n}]")
    if delays:
        labels = "".join(f"[a{i + 1}]" for i in range(len(delays)))
        audio_chain = ";".join(delays) + f";{labels}amix=inputs={len(delays)}:normalize=0,apad,atrim=0:{length:.3f}[aout]"
    else:
        audio_chain = f"anullsrc=r=48000:cl=stereo,atrim=0:{length:.3f}[aout]"

    part = OUT / f"{name}.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), *inputs,
         "-filter_complex", f"{video_chain};{audio_chain}",
         "-map", "[vout]", "-map", "[aout]",
         "-c:v", "libx264", "-preset", "medium", "-crf", "12", "-pix_fmt", "yuv420p", "-r", "60",
         "-c:a", "pcm_s16le", "-ac", "2", str(part).replace(".mp4", ".mov")])
    print(f"{name}: {length:.1f} s, {len(delays)} narration lines.")
    return Path(str(part).replace(".mp4", ".mov"))


def join(parts: list[Path]) -> Path:
    final = OUT / "trailarr-showcase.mp4"
    inputs = sum((["-i", str(p)] for p in parts), [])
    if len(parts) == 1:
        vchain, achain = "[0:v]null[v]", "[0:a]anull[a]"
    else:
        lengths = [float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                         "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout)
                   for p in parts]
        vchain, achain, offset, last_v, last_a = "", "", 0.0, "[0:v]", "[0:a]"
        for i in range(1, len(parts)):
            offset += lengths[i - 1] - FADE
            vchain += f"{last_v}[{i}:v]xfade=transition=fade:duration={FADE}:offset={offset:.3f}[xv{i}];"
            achain += f"{last_a}[{i}:a]acrossfade=d={FADE}[xa{i}];"
            last_v, last_a = f"[xv{i}]", f"[xa{i}]"
        vchain += f"{last_v}null[v]"
        achain += f"{last_a}anull[a]"
    run(["ffmpeg", "-y", "-v", "error", *inputs,
         "-filter_complex", f"{vchain};{achain};[a]loudnorm=I=-16:TP=-1.5:LRA=11[an]",
         "-map", "[v]", "-map", "[an]",
         "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(final)])
    return final


if __name__ == "__main__":
    names = sys.argv[1:] or ["part-a", "part-b"]
    final = join([render_part(n) for n in names])
    print(f"Wrote {final}.")
