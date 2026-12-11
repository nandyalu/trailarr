"""Fill the demo stack for the showcase video.

Run from scripts/showcase after `docker compose up -d`:
    python3 setup_demo.py           # Radarr, Sonarr and Plex: the demo library
    python3 setup_demo.py trailarr  # Trailarr: connections, TMDB key, profiles

The trailarr step reads the TMDB key from .data/tmdb_key.
"""

import json
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
MEDIA = HERE / ".data" / "media"
MOVIES_DIR = MEDIA / "movies"
TV_DIR = MEDIA / "tv"
# Every container sees .data/media as /media, so no host path shows in the video.
CONTAINER_MEDIA = "/media"
PLACEHOLDER = HERE / ".data" / "placeholder.mkv"

# (search term, tmdb id) — the id picks the right match.
MOVIES = [
    ("Dune Part Two", 693134),
    ("Oppenheimer", 872585),
    ("Inception", 27205),
    ("Interstellar", 157336),
    ("The Batman", 414906),
    ("Spider-Man Across the Spider-Verse", 569094),
    ("Everything Everywhere All at Once", 545611),
    ("Top Gun Maverick", 361743),
    ("Arrival", 329865),
    ("Blade Runner 2049", 335984),
    ("Mad Max Fury Road", 76341),
    ("Parasite", 496243),
    ("RRR", 579974),
    ("Spirited Away", 129),
    ("Godzilla Minus One", 940721),
    ("Knives Out", 546554),
    ("The Martian", 286217),
    ("Coco", 354912),
    ("Past Lives", 666277),
    ("John Wick", 245891),
    ("Inside Out 2", 1022789),
    ("Sintel", 45745),
    ("Tears of Steel", 133701),
    ("Big Buck Bunny", 10378),
]

# (search term, tvdb id)
SERIES = [
    ("Severance", 371980),
    ("The Bear", 403294),
    ("Shogun 2024", 392573),
    ("Arcane", 371028),
    ("Stranger Things", 305288),
    ("The Last of Us", 392256),
    ("Andor", 393189),
    ("Breaking Bad", 81189),
]


def api_key(app: str) -> str:
    text = (HERE / ".data" / app / "config.xml").read_text()
    return re.search(r"<ApiKey>([^<]+)</ApiKey>", text).group(1)


def call(port: int, key: str, method: str, path: str, body=None, prefix="api/v3"):
    req = urllib.request.Request(
        f"http://localhost:{port}/{prefix}/{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"X-Api-Key": key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:  # nosec B310  # fixed localhost URL
        data = resp.read()
    return json.loads(data) if data else None


def make_placeholder() -> None:
    if PLACEHOLDER.exists():
        return
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
         "color=c=black:s=320x180:d=2", "-f", "lavfi", "-i",
         "anullsrc=r=48000:cl=stereo", "-t", "2", "-c:v", "libx264",
         "-c:a", "aac", "-shortest", str(PLACEHOLDER)],
        check=True,
    )


def safe(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "", name)


def inside(path: Path) -> str:
    """The path of a host media folder, as the containers see it."""
    return f"{CONTAINER_MEDIA}/{path.relative_to(MEDIA)}"


def ensure_root(port: int, key: str, path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    roots = call(port, key, "GET", "rootfolder")
    if not any(r["path"].rstrip("/") == inside(path) for r in roots):
        call(port, key, "POST", "rootfolder", {"path": inside(path)})


def setup_movies() -> None:
    key = api_key("radarr")
    ensure_root(7878, key, MOVIES_DIR)
    profile = call(7878, key, "GET", "qualityprofile")[0]["id"]
    have = {m["tmdbId"] for m in call(7878, key, "GET", "movie")}
    for term, tmdb in MOVIES:
        if tmdb in have:
            continue
        found = call(7878, key, "GET", f"movie/lookup/tmdb?tmdbId={tmdb}")
        folder = MOVIES_DIR / safe(f"{found['title']} ({found['year']})")
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy(PLACEHOLDER, folder / f"{folder.name}.mkv")
        found.update(
            qualityProfileId=profile,
            rootFolderPath=inside(MOVIES_DIR),
            path=inside(folder),
            monitored=True,
            addOptions={"searchForMovie": False},
        )
        call(7878, key, "POST", "movie", found)
        print(f"Added movie {folder.name}.")
    call(7878, key, "POST", "command", {"name": "RescanMovie"})


def setup_series() -> None:
    key = api_key("sonarr")
    ensure_root(8989, key, TV_DIR)
    profile = call(8989, key, "GET", "qualityprofile")[0]["id"]
    have = {s["tvdbId"] for s in call(8989, key, "GET", "series")}
    for term, tvdb in SERIES:
        if tvdb in have:
            continue
        found = call(8989, key, "GET", f"series/lookup?term=tvdb:{tvdb}")[0]
        folder = TV_DIR / safe(f"{found['title']} ({found['year']})")
        seasons = [s["seasonNumber"] for s in found["seasons"] if s["seasonNumber"] > 0]
        for n in seasons:
            season_dir = folder / f"Season {n:02d}"
            season_dir.mkdir(parents=True, exist_ok=True)
            ep = season_dir / f"{folder.name} - S{n:02d}E01.mkv"
            shutil.copy(PLACEHOLDER, ep)
        found.update(
            qualityProfileId=profile,
            rootFolderPath=inside(TV_DIR),
            path=inside(folder),
            monitored=True,
            seasonFolder=True,
            addOptions={"searchForMissingEpisodes": False},
        )
        call(8989, key, "POST", "series", found)
        print(f"Added series {folder.name} ({len(seasons)} seasons).")
    call(8989, key, "POST", "command", {"name": "RescanSeries"})


def setup_plex() -> None:
    """Name the server and add the libraries. The unclaimed Plex needs no token here."""
    urllib.request.urlopen(urllib.request.Request(  # nosec B310  # fixed localhost URL
        "http://localhost:32400/:/prefs?FriendlyName=Trailarr%20Demo", method="PUT"))
    have = urllib.request.urlopen("http://localhost:32400/library/sections").read().decode()  # nosec B310  # fixed localhost URL
    for name, kind, agent, scanner, folder in [
        ("Movies", "movie", "tv.plex.agents.movie", "Plex Movie", MOVIES_DIR),
        ("TV Shows", "show", "tv.plex.agents.series", "Plex TV Series", TV_DIR),
    ]:
        if f'title="{name}"' in have:
            continue
        query = urllib.parse.urlencode({
            "name": name, "type": kind, "agent": agent, "scanner": scanner,
            "language": "en-US", "location": inside(folder),
        })
        urllib.request.urlopen(urllib.request.Request(  # nosec B310  # fixed localhost URL
            f"http://localhost:32400/library/sections?{query}", method="POST"))
        print(f"Added Plex library {name}.")


def setup_trailarr() -> None:
    """Connect Trailarr to the demo apps and set it up as the guide would."""
    env = (HERE / ".data" / "trailarr" / ".env").read_text()
    key = re.search(r"^API_KEY=['\"]?([^'\"\n]+)", env, re.M).group(1)

    def trailarr(method, path, body=None):
        return call(7891, key, method, path, body, prefix="api/v1")

    have = {c["arr_type"] for c in trailarr("GET", "connections/")}
    for name, kind, url, arr_key in [
        ("Radarr", "radarr", "http://localhost:7878", api_key("radarr")),
        ("Sonarr", "sonarr", "http://localhost:8989", api_key("sonarr")),
        # The unclaimed demo Plex trusts localhost, so any token works.
        ("Plex", "plex", "http://localhost:32400", "demo-plex-token"),
    ]:
        if kind in have:
            continue
        trailarr("POST", "connections/", {
            "name": name, "arr_type": kind, "url": url, "api_key": arr_key,
            "monitor_new_media": True, "path_mappings": [],
        })
        print(f"Added Trailarr connection {name}.")

    tmdb = (HERE / ".data" / "tmdb_key").read_text().strip()
    trailarr("PUT", "settings/update", {"key": "tmdb_api_key", "value": tmdb})
    # Profile 1 is the default movie profile, profile 2 the default series profile.
    # "copy" skips the video conversion, so the demo downloads take seconds, not minutes.
    for profile, setting, value in [
        (1, "video_format", "copy"),
        (2, "video_format", "copy"),
        (1, "language", "original"),
        (1, "notify_plex", True),
        (2, "per_season", True),
        (2, "notify_plex", True),
    ]:
        trailarr("POST", f"trailerprofiles/{profile}/setting", {"key": setting, "value": value})
    trailarr("PUT", "settings/update", {"key": "downloads_enabled", "value": True})
    trailarr("POST", "setup/complete")
    print("Trailarr is set up. Downloads are on.")

    # The video downloads the Sintel trailer live, so leave it without one.
    media = trailarr("GET", "media/all_raw")
    sintel = next(m["id"] for m in media if m["title"] == "Sintel")
    trailarr("POST", f"media/{sintel}/monitor?monitor=false")

    tasks = {t["task_name"]: t["id"] for t in trailarr("GET", "tasks/")}
    trailarr("POST", f"tasks/{tasks['Refresh Video Lists']}/run")
    for _ in range(120):
        if all(m["last_videos_refresh"] for m in trailarr("GET", "media/all_raw")):
            break
        time.sleep(2)
    # The "Download Missing Trailers" task waits 2 to 5 minutes between downloads.
    # A download from the media page does not, so queue one for each item (and season).
    queued = 0
    for m in trailarr("GET", "media/all_raw"):
        if m["id"] == sintel or m["downloaded_at"]:
            continue
        if m["is_movie"]:
            trailarr("POST", f"media/{m['id']}/download?profile_id=1")
            queued += 1
        else:
            for season in range(1, m["season_count"] + 1):
                trailarr("POST", f"media/{m['id']}/download?profile_id=2&season={season}")
                queued += 1
    print(f"Trailarr has {queued} downloads in its queue. When they are done, run: python3 state.py save ready")


if __name__ == "__main__":
    if sys.argv[1:] == ["trailarr"]:
        setup_trailarr()
    else:
        make_placeholder()
        setup_movies()
        setup_series()
        setup_plex()
