"""Speak each line of narration.json with Kokoro, and write the clip lengths.

Run from scripts/showcase:
    uvx --with kokoro-onnx --with soundfile python narrate.py

The Kokoro model files go in .data/voices (see the README for the download links).
Output: out/audio/<line id>.wav and out/audio/durations.json (seconds).
"""

import json
from pathlib import Path

import soundfile as sf
from kokoro_onnx import Kokoro

HERE = Path(__file__).resolve().parent
VOICES = HERE / ".data" / "voices"
OUT = HERE / "out" / "audio"
VOICE = "af_heart"
SPEED = 1.0

# Kokoro reads some names badly. Spell them as they sound; captions keep the real text.
SAY_AS = {"TMDB": "T M D B", "/setup": "slash setup"}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    lines = json.loads((HERE / "narration.json").read_text())
    kokoro = Kokoro(str(VOICES / "kokoro-v1.0.onnx"), str(VOICES / "voices-v1.0.bin"))
    durations = {}
    for line_id, text in lines.items():
        spoken = text
        for word, sound in SAY_AS.items():
            spoken = spoken.replace(word, sound)
        samples, rate = kokoro.create(spoken, voice=VOICE, speed=SPEED, lang="en-us")
        sf.write(OUT / f"{line_id}.wav", samples, rate)
        durations[line_id] = round(len(samples) / rate, 3)
        print(f"{line_id}: {durations[line_id]} s")
    (OUT / "durations.json").write_text(json.dumps(durations, indent=2))
    print(f"Total: {sum(durations.values()):.1f} s")


if __name__ == "__main__":
    main()
