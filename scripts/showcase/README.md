# Showcase video

These scripts record the Trailarr showcase video. A local demo stack (Radarr, Sonarr, Plex and a Trailarr built from this repository) supplies the screens, Playwright drives a browser, Kokoro speaks the narration, and ffmpeg makes the final video with captions and callouts.

All data goes into `.data/` and all output goes into `out/`. Git ignores both folders.

## Requirements

- Docker with Compose, Xvfb, ffmpeg, Node.js, Python 3 and `uv`.
- A TMDB API key in `.data/tmdb_key`. The scripts read the key from this file and mask it on screen.
- The Kokoro model files `kokoro-v1.0.onnx` and `voices-v1.0.bin` in `.data/voices/`, from the [kokoro-onnx releases](https://github.com/thewh1teagle/kokoro-onnx/releases).

## Steps

Run each command from this folder.

1. Build the frontend: `cd ../../frontend && npm run build`. The Trailarr container uses `frontend-build/` and `backend/` from this repository.
2. Start the stack: `docker compose up -d --build`.
3. Make the demo library: `python3 setup_demo.py`. This adds placeholder movies and series to Radarr, Sonarr and Plex.
4. Save the empty Trailarr: `python3 state.py save fresh`.
5. Set up Trailarr and download the trailers: `python3 setup_demo.py trailarr`, then wait for the downloads. Then run `python3 state.py save ready`.
6. Make the narration: `uvx --with kokoro-onnx --with soundfile python narrate.py`.
7. Record part A: `python3 state.py load fresh`, wait about 45 seconds, then `node record.mjs part-a`.
8. Record part B: `python3 state.py load ready`, wait about 45 seconds, then `node record.mjs part-b`.
9. Make the video: `python3 render.py part-a part-b`. The result is `out/trailarr-showcase.mp4`.

## Files

- `narration.json` — the narration lines. The captions show the same text.
- `scenes.mjs` — the scenes of each part.
- `lib/stage.mjs` and `lib/overlay.js` — the browser, the recording, the cursor, the captions, the callouts and the cards.
- `render.py` — removes the cuts, places each narration clip, and joins the parts.
