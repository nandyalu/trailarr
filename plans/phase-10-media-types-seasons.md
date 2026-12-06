# Phase 10 — Movie/Series Profiles + Season Trailers

**Status:** implemented on `feat/phase10-media-types-seasons` (steps 1–9 done Dec 6, 2026); waits for the end-to-end season check and the v0.15.0 release · **Release:** v0.15.0, target ~early January 2027 (moved from ~December 2026 on Dec 6, 2026; R0) · **Depends on:** Phases 8, 9; Tags track Stage 1 (v0.14.4).
This is the release with the accepted breaking change.

Refreshed against the v0.14.5 code on Dec 6, 2026. Paths, names and claims below match the `dev` branch at commit `8c3b5134`. Items marked **Refresh note** record a conflict between the code and a settled decision, or a gap the old plan did not see. Each note carries a recommendation that execution follows unless the maintainer says otherwise. Answered on Dec 6, 2026: R0 (re-dated), R1 (measured: no lookup), R2 (option a), W2 (disable). R8 done: `config-dev` is a copy of production from Dec 6, 2026.

## Objective

Profiles become explicitly for movies or series (`for_movies: bool` — maintainer's decision over a BOTH enum, accepting a one-time classification migration). Series profiles may enable per-season trailers: one trailer per season up to `season_count`, from TMDB season videos. Tags Stage 2 (`track-tags.md`) ships in the same release: a profile filter may use `tags`. Closes [#684](https://github.com/nandyalu/trailarr/issues/684) (season support).

## Design decisions (settled)

1. **`trailerprofile.for_movies` (bool, no BOTH)** + classification migration:
   - Profile has an `is_movie` customfilter condition → classify from its value (and REMOVE that filter row — now redundant).
   - Else name/filter keyword heuristics: movie/film → movies; series/tv/show/season → series.
   - Unclassifiable → `for_movies=True` AND `enabled=False`, surfaced prominently (startup log + release notes + a "needs review" mark on the profile, see R9) for the user to set correctly and re-enable. **Disabling is the breaking part — loud comms.**

   **Refresh note (config-dev result):** the three profiles in `config-dev` all classify from their `is_movie` filter: `Movie Trailers` → movies, `Series Trailers` → series, `Movie Trailers - Copy` (disabled) → movies. Zero profiles become disabled. Same result on the Dec 6, 2026 copy (R8).
2. **Matching:** `for_movies` gates before customfilter evaluation (and before attribution matching). The `is_movie` filter field stays valid for VIEW filters, removed from profile-filter validation.

   **Refresh note:** `find_matching_profiles` in `services/profiles.py` is already the one helper. All 8 call sites go through it (attribution, `pick_profile_for_download`, the pending view, the failing view, the work list and the eligible-profile read in `services/trailers/trailers/missing.py`). Put the gate inside it, as the first check in the loop. The frontend does not match profiles: `applyCustomFilter` serves views only. Two paths do NOT go through the helper and need the gate too: `batch_download_trailers(profile_id, media_ids)` and `search_for_trailer(media_id, profile_id)` in `api/v1/media.py` take any profile the user picks. Refuse a movie profile for a series (and the reverse) with a clear message, as Phase 9 refused a search for a profile that cannot search.
3. **`per_season: bool`** on series profiles (UI hidden/disabled for movie profiles). Units: seasons `1..media.season_count` (skip 0/specials). `season_count` grows → new pending units appear automatically (feature); shrinks → orphan-season downloads kept, never re-downloaded (units only ever *demand*, satisfaction is per existing unit).
4. **`download.season_number`** (nullable int, additive). Satisfaction for per-season profiles: per unit `(profile, season=N)` an active download with that `season_number`. DownloadAttempt `unit` carries `"s<NN>"` values — the Phase 2 key shape pays off; no migration.

   **Refresh note (scope):** the key shape is ready (`downloadattempt.unit`, `DEFAULT_UNIT = "default"`), but nothing above it knows units. `evaluate_satisfaction` in `services/satisfaction.py` returns `unsatisfied` as a list of profiles, and `ProfileSatisfaction` has one entry per profile. The work list, the eligible-profile read, the pending view and `download_trailer` all take a profile, not a unit. This is the largest code change of the phase. Make `unsatisfied` a list of `(profile, season)` units, where `season=None` is the `default` unit. A profile with `per_season=False` gives exactly one unit, so the whole suite must stay green with no per-season profile before any season work starts (Execution step 4).
5. **Resolution: TMDB season videos by default** (`/tv/{tmdb_id}/season/{n}/videos`, candidates stored with `season=N`). Missing tmdb_id → the unit waits, Issue feed.

   **Phase 9 note (Oct 8, 2026):** "no search" is now a per-profile setting, not a rule: `trailerprofile.search_youtube` (default on; turned off when a profile leaves the Trailer type; `always_search` needs it on). Treat `per_season` the same way as a non-trailer type: turning it on turns `search_youtube` off, and a person may turn it back on (a season search query could use `{season_number}`). The "waits for TMDB" state for a search-off profile with no candidate already exists (Phase 9 W3: `awaiting_tmdb` in `services/satisfaction.py`, skipped by the download task, fed to the refresh task); season units reuse it per unit.

   **Refresh note:** the TMDB client already takes a season: `get_videos(..., season=N)` in `services/tmdb/api_manager.py` builds the season path, `to_candidates(..., season=)` in `services/tmdb/videos.py` stores it, and `mediavideo.season` exists (Phase 8). `TMDBRefresh.refresh_media` in `services/tmdb/refresh.py` asks only for the show list today. See R1 and R2 for two gaps.
6. **Naming/placement.** Settled by the research below; the folder detail is R3.

   **Phase 9 note:** the per-type names live in `database/models/video_type.py` (`FILE_SUFFIXES`, `FOLDER_NAMES`, the `{video_type}` token in `services/trailers/trailer_file.py`). Plex reads season extras from `Season XX/<type folder>/` (Phase 9 decision 2 research); add the season folder in front of the type folder there, not a prefix in the name.

   **Refresh note (research, Dec 6, 2026):** both players read a type folder inside the season folder. The [Plex TV extras article](https://support.plex.tv/articles/local-files-for-tv-show-trailers-and-extras/) shows `Season 01/Behind The Scenes/…`, and the [Jellyfin shows page](https://jellyfin.org/docs/general/server/media/shows) shows a `trailers` folder inside a season folder. Known limits, for the docs: Plex needs the `Use local assets` and `Find extras` options, and not every Plex app shows season extras. On Jellyfin, forum reports say season extras can fail to show when `Automatically merge series that are spread across multiple folders` is on. So the season unit writes to `<season folder>/<type folder>/<name>`, and templates gain `{season_number}`.
7. Season-video refresh calls are gated to media matched by an enabled per-season profile (protects TMDB quota — a 500-series library × seasons is the cost center).
8. **Profile presets + import/export** (adoption item, added July 2026): profiles export/import as JSON (customfilter + settings, minus ids), plus a small built-in preset gallery ("Compact 1080p", "Original language", "Extras pack") selectable in the profile-create flow. Timed here because the profile schema is final after this phase. Import validates against current schema and reports what it created; version-stamp the JSON for forward compat.

   **Refresh note:** nothing of this exists yet. The schema grew since July: the export must carry `video_type`, `search_youtube`, `always_search`, `language`, `upgrade_to_tmdb`, `delete_replaced_trailer`, `replace_unknown_videos`, `for_movies` and `per_season`. A tag in a filter is a tag id (`TAG_COLS` in `database/models/filter.py`), so export writes the tag name, and import finds or creates the tag by name. Recommended stamp: `{"format": 1, "app_version": "0.15.0"}`; import refuses a `format` it does not know.

## Refresh notes

- **R0 — dates. Answered Dec 6, 2026:** re-dated. v0.15.0 moves to ~early January 2027 and v1.0.0 to ~late January 2027, at the plan's own estimates (~4 weeks for this phase, ~3 for Phase 11). The README ladder, `phase-11-issues-v1.md` and `docs/references/roadmap.md` carry the same dates.
- **R1 — series without a TMDB id. Measured Dec 6, 2026: no lookup.** The July copy showed 0 of 246 series with a `tmdb_id`, because it was older than the Sonarr `tmdbId` parsing took effect for those rows. On the Dec 6 copy, 283 of 285 series have one. The other 2 are Plex-only and have no `tvdb_id` either, so a TMDB `/find` lookup by TVDB id could not help them. Their per-season units wait, and Phase 11's `missing-tmdb-id` Issue shows them. No new column, no lookup.
- **R2 — one video in two lists. Answered Dec 6, 2026: option (a).** `mediavideo` is unique on `(media_id, video_id)` (`uq_mediavideo_media_video`), but `replace_source_rows` in `database/manager/mediavideo.py` reads and replaces one `(source, season)` group. When TMDB lists the same video for the show and for a season, or for two seasons, the second insert raises `IntegrityError`. This is the trap Phase 9 met with types ("What Phase 8 left"), now with seasons. Options: (a) make the key `(media_id, season, video_id)` — a table rebuild in SQLite, and every lookup by `(media, video_id)` adds the season; (b) keep one row per video, and let the most specific list (the season) take it — the show unit then loses that candidate; (c) refresh the show and all its seasons in one `replace_source_rows` call, as Phase 9 did for types, with (b) as the rule inside it. Decided: (a). A season trailer that is also the show trailer is a correct candidate for both units.
- **R3 — the season folder on disk.** The library decides the folder name, not Trailarr: Sonarr may write `Season 1`, `Season 01`, or no season folders at all (series option `seasonFolder`). Recommended: use the existing folder that matches season N (`Season 1`, `Season 01`, `S01`, case ignored); when the show has none, create `Season {NN}`. Do not invent a name the library does not use.
- **R4 — a season file already on disk.** The scan is recursive (`MediaScanner.get_folder_files` in `services/files/media_scanner.py`), so a file in `Season 01/Trailers/` is already found today as a trailer row with no season. A show-level trailer profile can claim it as the show trailer. After this phase: the migration backfills `download.season_number` from the path for every existing row (ownership does not change, so the upgrade starts no download); a file with a season claims only a unit of that season; a show-level unit never claims a season file. Season detection goes into `classify_extra_name` in `database/models/video_type.py`, or next to it.
- **R5 — Plex options on a per-season profile.** `skip_if_plex_trailer` reads a show-level Plex flag, which says nothing about one season. Hide it for a per-season profile. That is a third gate in the editor, next to `searchOn()` and `isTrailerProfile()` (`edit-profile.component.ts`), with a note in `edit-profile/video-type.ts` beside `searchNote` and `nonTrailerPlexNote`.
- **R6 — Tags Stage 2 rides this release.** Remove the profile rejection of `tags` (`PROFILE_DEFERRED_COLS` in `database/models/filter.py`), keep the comment that says why tags are not view-only, and add a profile case to `tests/services/test_filter_parity.py`. Details and exit criteria in `track-tags.md`, Stage 2.
- **R7 — release fixture.** The newest fixture is `v0_13_1_hacky_extras.sql`. v0.14.0 (video types) and v0.14.4 (tags) changed the schema with no fixture. Add `v0_14_5_profiles.sql`: the two default profiles, a single match-all profile with a generic name (W2), a profile named "TV" with no `is_movie` filter, a profile filter on a tag, and a series with a trailer in `Season 01/Trailers/`.
- **R8 — config-dev. Done Dec 6, 2026.** `config-dev/trailarr.db` is now a read-only SQLite backup of the production container on nebula, at Alembic `d52ecd344afb` (v0.14.4 tags), `integrity_check` ok. The July copy is kept as `config-dev/trailarr-20260711.db`. Facts from it: 3,528 movies and 285 series; 862 seasons in all (season counts 1–28; 144 series have 1 season), so a per-season profile over the whole library asks TMDB about 862 season lists on its first refresh (W8); 176 series downloads, none in a season folder (R4 backfill changes no row here); no tags yet.
- **R9 — where a disabled profile shows.** Phase 11's Issues section ships after this release, so the "profile needs review" Issue does not exist yet. Until then: a startup log line that links the docs section, a "Needs review" mark on the profile card in Settings, and the release notes. The mark is cleared when the user saves the profile. Phase 11 takes the same flag as its Issue source.
- **R10 — related issues.** [#684](https://github.com/nandyalu/trailarr/issues/684) is the season request (the reply links this file). [#764](https://github.com/nandyalu/trailarr/issues/764) is served by Tags Stage 2 (see `track-tags.md`). [#780](https://github.com/nandyalu/trailarr/issues/780) asks for official TMDB trailers; `to_candidates` already puts an official video first inside each type (`services/tmdb/videos.py`), so it is not part of this phase — triage it on its own.

## Wargame

- W1. Default profiles ("Movie Trailers"/"Series Trailers") classify cleanly via their `is_movie` filters — migration test asserts 0 disabled profiles on a default DB.
- W2. User's single match-all profile (no is_movie filter, generic name) → disabled ⚠️ — the loudest scenario; release notes must lead with it ("you may need to duplicate it into a movie + a series profile"). Consider a migration special case: if the library has BOTH movies and series and the profile matched both, auto-duplicate into two enabled profiles (suffix " (Movies)"/" (Series)") instead of disabling. **Answered Dec 6, 2026: disable, do not auto-duplicate** (with the "Needs review" mark, R9). The reason: a duplicate needs its own customfilter row, and the existing downloads of the profile belong to one of the two copies; the series copy then owns no downloads and downloads a trailer for every series again. Disabling avoids that.
- W3. Anime/specials: season 0 skipped by design; document.
- W4. `season_count=0` series (announced shows): zero units → nothing pending. Good.
- W5. A season with no TMDB videos: pending forever in the `awaiting_tmdb` state (Phase 9 W3, built Oct 8, 2026: no attempt, no backoff, refresh task re-asks TMDB every 7 days) — Issues surface it; no retry storm. Make the state per unit.
- W6. Attribution/claiming with seasons: unattributed season files (users with existing season-trailer collections) — classifier needs season detection from the path (`Season 01`, `S01`) to claim into `(profile, season)`; else leave unattributed. Claims and attribution already match on `video_type` (`evaluate_satisfaction`, `pick_profile_for_download`, `attribute_unattributed_downloads`), so add the season to the same match. See R4: such a file can already be claimed today by a show-level profile.
- W7. Media flips movie↔series (rare Arr edge): downloads keep season numbers; matching changes; no crash — test.
- W8 (new). A 28-season show (the largest in `config-dev`) with a per-season profile: 28 units, 28 TMDB season calls on the first refresh. The refresh cache in `api_manager.py` holds one run; the 7-day cadence holds after it. Check that the first refresh of a large library stays inside the TMDB rate limit (`_retry_after` handles a 429).
- W9 (new). A user turns `per_season` on for a series profile that already owns a show-level trailer: the show-level download stays and keeps its owner, and the season units are new demand. Turning `per_season` off again leaves the season downloads on disk and owned. Nothing is deleted by a profile setting.

## Pitfalls

- The for_movies gate goes inside `find_matching_profiles`, not at call sites, plus the two manual paths in the decision 2 refresh note. Phase 9 left `pick_profile_for_download` with a `video_type` argument and the profile sort ascending by `priority` ("lowest number first").
- Profile editor: the Search section is gated by `searchOn()` and the Plex section by `isTrailerProfile()` (Phase 9); `per_season` adds a third gate (R5). Keep the notes (`searchNote`, `nonTrailerPlexNote`) in `edit-profile/video-type.ts`.
- Season-unit expansion must not explode the pending endpoint/matrix UI for 30-season shows — matrix groups per profile with a season sub-list, collapsed by default.
- Batch download endpoints take profile ids — per-season batch semantics: download all missing units. A manual download from the details page needs a season choice for a per-season profile.
- The default `search_query` contains the `{is_movie}` token. It reads `media.is_movie`, which stays, so it needs no change.
- OpenAPI/client regen; filter validation changes; docs (profiles + a new season trailers page).

## Execution steps

Each step keeps the app releasable.

1. Fixture `v0_14_5_profiles.sql` (R7). Migration: `trailerprofile.for_movies`, `trailerprofile.per_season` (default false), `download.season_number`, the classification data migration with its report in the log, the `is_movie` filter-row removal, and the `season_number` backfill from paths (R4). The R2 key change to `(media_id, season, video_id)`.
2. The for_movies gate in `find_matching_profiles` and in the two manual paths; profile-filter validation rejects `is_movie`. The "Needs review" mark (R9).
3. Tags Stage 2 (R6).
4. Units: `evaluate_satisfaction` returns `(profile, season)` units; work list, pending view and attempts carry the unit. With no per-season profile, behavior is identical: full suite green, no test changed except for the new shape.
5. TMDB season lists: the gated refresh (decision 7).
6. Placement (R3) and the `{season_number}` token; season detection and claims (R4, W6).
7. API and UI: the movie/series choice first in the create flow, the `per_season` toggle and its gates (R5), the season sub-list in the pending matrix, the season choice for a manual download, OpenAPI regen.
8. Presets and import/export (decision 8).
9. Comms: startup log line, docs, release notes, roadmap.

## Verification

- Migration matrix on every fixture, including W1/W2 and the new `v0_14_5_profiles.sql`; the gauntlet asserts 0 disabled profiles on a default DB.
- The `config-dev` copy (R8): the maintainer reviews the classification report before release.
- Scratch: a series with 3 seasons and a TMDB key → 3 downloads in the right season folders, with correct names; Plex and Jellyfin show them per season. Growth test: bump `season_count` → 1 new pending unit. Idempotence: two task runs → zero repeat downloads.
- A show with no season folders, and one with `Season 1` folders (R3).
- A user season file in `Season 02/Trailers/` before upgrade: after upgrade it is owned as season 2 and no download starts (R4).

## Docs to update

- **New season-trailers docs page** (pitfalls deliverable) under the profiles docs: enabling `per_season`, units = seasons 1..season_count (season 0/specials skipped by design — W3), TMDB sourcing (needs key + TMDB id), the folder rule (R3) and the player options from decision 6 (Plex `Use local assets` and `Find extras`; the Jellyfin merge option), what happens when season_count grows/shrinks.
- `docs/user-guide/settings/profiles/…` — `for_movies` on every relevant page: the create flow (movie vs series is now the first choice), settings reference, and the examples page (both default examples' `Is Movie` filters are GONE — replaced by the profile type; rewrite Examples 1/2 again, third rewrite after Phases 2 and 5, so check git history for what they should build on). Plus the Tags Stage 2 recipe from `track-tags.md`.
- **Breaking-change guidance** (W2, the disabled-profile scenario): a docs section for "my profile was disabled after upgrading" — how classification worked, how to set the type and re-enable, when to duplicate into movie+series pairs. Release notes and the startup log line link here.
- **Profile presets + import/export** (decision 8): document under profiles docs — export format caveats (no ids, tag names, version-stamped), preset gallery contents.
- `docs/user-guide/settings/profiles/filters.md` — `is_movie` is a view field only; `tags` is now allowed in a profile filter, with the reason.
- `docs/getting-started/03-setup/profiles.md` — the guided-setup profile description must reflect movie/series split + presets as the new starting point.
- `docs/troubleshooting/faq.md` — anime/specials (W3: season 0 skipped); season-trailer player support per decision 6.
- Stale-claim grep: `Is Movie`, `is_movie`, "one trailer per series".
- Release notes: W2 leads; `Closes #684`; roadmap tick.

## Exit criteria

Classification report clean on a current config-dev copy; season satisfaction idempotent (two runs → zero repeat downloads); breaking-change comms in release notes + roadmap page updated; Tags Stage 2 exit criteria met; Docs section executed (season page live, examples rewritten).

## Execution notes

Work runs on the branch `feat/phase10-media-types-seasons`, from `dev` at `78841497`.

**Steps 1–2 — done Dec 6, 2026 (`96e03103`).** Migration `c0ed75f97373`, the kind gate in `find_matching_profiles`, `check_profile_kind` for the four paths where a person picks the profile (download, batch, search, assign), `needs_review` cleared on save, fixture `v0_14_5_profiles.sql`, and `tests/test_phase10_profile_kind_migration.py`. Checked on a copy of the production snapshot: the 3 profiles classify from their `Is Movie` filter, none is disabled, and the pending work list is the same 56 items before and after the upgrade.

Deviations from the steps as written, with the reason:

1. **The R4 claim rule moved into step 2.** The fixture showed it at once: the attribution pass gave the season-2 file to a disabled show-level profile. `can_claim` in `services/profiles.py` is now the one rule for attribution, the scan and `evaluate_satisfaction`: same type, and no season. Step 6 extends it to per-season units. The scan and `record_new_trailer_download` record `season_number` from the path (`season_from_path` in `database/models/video_type.py`).
2. **The R2 key change moves to step 5.** It changes how `replace_source_rows` reads rows, so it goes in with the season refresh that needs it.
3. **Classification also reads a Connection condition** (Radarr → movies, Sonarr → series), between the `Is Movie` condition and the name. A profile with `Is Movie` conditions that contradict each other is disabled and marked for review: without them it would match every movie.
4. **The UI cannot set the kind yet.** A new profile is for movies until step 7. The branch does not ship before step 7.

**Step 3 — done Dec 6, 2026.** Tags Stage 2: a profile filter may use `tags`. `matches_filters` reads the tag ids of a media item only when a filter uses tags (`tag_manager.read_ids_for_media`, the same lazy pattern as `has_videos`). The shared parity fixture has 8 tag cases, so the backend and `applyTagFilter` must agree. The filter editor offers `Tags` to a profile and no longer offers `Is Movie` (`profileReplacedFilterKeys`). Checked in the real app: the profile field picker lists Tags and not Is Movie, and a migrated default profile shows no condition. The docs of `track-tags.md` (filters page, examples recipe) go with the step 9 docs.

**Step 4 — done Dec 6, 2026.** `evaluate_satisfaction` works on units. A `ProfileUnit` is a profile and a season. A per-season profile has one unit for each season from 1 to `season_count`, and a show with no season has no unit (W4). Any other profile has one unit, with season None, and keeps the rule from before: any download that it owns satisfies it. A season unit needs a download of its own season, or claims an unowned file of that season. `SatisfactionResult.units` is the work: the download task, the attempts (`unit_key`: `"default"`, `"s01"`, ...), the pending list and the failing-downloads banner use it. `unsatisfied` still lists each profile once. `download_trailer(season=)` records the season on the download and clears the attempt of that unit only. `PendingSummaryItem` and `FailingDownload` have a `season` field (OpenAPI and `models/pending.ts` updated). The matrix row of a per-season profile shows its first pending season. The rows of the seasons come in step 7. The existing tests changed only for the new shape: helpers got `per_season=False`, and calls pass units. `tests/services/test_satisfaction_seasons.py` covers the season units. Checked on a copy of the production snapshot: with no per-season profile, the work list is the same 56 items. With `Series Trailers` set to per-season, the list has 81 season units, which is the sum of `season_count` over the 16 monitored series, and the 52 movie items do not change.

Open points for later steps:

1. **Attribution and the disk scan still give one file to a profile** (`pick_profile_for_download` skips a profile in `used_profile_ids`). A per-season profile takes the first season file there. The next season files stay unowned, and the download task claims each one for its season. Step 6 (W6) makes the used set per unit.
2. **A profile that changes to per-season keeps its show trailers.** They satisfy no season unit, so each season downloads. The step 7 toggle must say this before the person saves.
3. **The candidates are not per season yet.** `_videos_for_season` gives a season unit no known video until the video rows get a season in step 5. `_last_tried_video_id` reads the first attempt of the profile; step 5 makes it read the attempt of the unit.

**Step 5 — done Dec 6, 2026.** Migration `221e34808e3c` changes the key of `mediavideo` to `(media_id, season, video_id)` (R2, option a). SQLite treats two NULL values as different in a unique key, so the key is a unique index on `coalesce(season, -1)`; the model declares the same index, so a new database gets it from `create_all`. The downgrade keeps one row for each video, the row of the show. Every manager lookup by video now adds the season (`_season_is`): `replace_source_rows` takes over a row of another source only in the same season, and `add_user_video`, `delete_video` and `relabel_as_user` read one season. `read_candidates(any_season=True)` and `read_candidates_by_media` give every season, and `evaluate_satisfaction` splits them per unit. `TMDBRefresher.refresh_media` asks for the list of each season from 1 to `season_count` when an enabled per-season profile matches the series (decision 7, `seasons_to_refresh`). `download_trailer(season=)` reads the candidates of its season, the attempt of its unit (`_last_tried_video_id`), and stores a search result with the season. A season unit does not ask Plex (`skip_if_plex_trailer`, R5).

Deviation: **a season unit searches YouTube only when the search query has `{season_number}`** (`can_search` in `services/profiles.py`, new token in `VALID_YT_DICT`). The query of the show finds the show trailer, and a download of it for each season would be wrong on every season. Without the token, the unit waits for TMDB (`awaiting_tmdb`, no attempt), the same as a profile with Search YouTube off. The decision 5 note said a person may turn search back on; this rule makes that safe. Step 7 tells the person in the editor, and step 9 documents the token.

Checked on a copy of the production snapshot, with the real manager and database and a stubbed TMDB: with no per-season profile, the work list is the same 56 items. With `Series Trailers` per-season and search off, all 81 season units wait for TMDB before a refresh. A refresh of the 16 monitored series makes 97 calls (16 show lists and 81 season lists), stores 81 season rows with no key error where a show list and a season list share a video, and then all 81 units are pending. The 52 movie items do not change.

Open point: a new season gets its list at the next refresh of the series, which can be up to 7 days later (`VIDEOS_TTL`). Until then its unit waits for TMDB. Step 6 or a later step can treat a series with a season unit and no season list as stale.

**Step 6 — done Dec 6, 2026.** Placement (R3): `move_trailer_to_folder(season=)` puts the video of a season unit into the season folder, in front of the type folder: `<show>/Season 02/Trailers/<name>`. `season_folder` in `services/trailers/trailer_file.py` uses the existing folder of the season, whatever its name (`Season 2`, `Season 02`, `S02`, case ignored), and creates `Season NN` when the show has none. Without a type folder, the video goes into the season folder itself. The video of the show stays where it was. `season_of_folder` in `database/models/video_type.py` reads one folder name, and `season_from_path` uses it. The `{season_number}` token works in a file name and in a custom folder (`VALID_FILE_DICT`), and the replaced-name rename of an upgrade gets the same season. Claims (W6): `unit_taken` in `services/profiles.py` says whether the unit of a file already has a download of the profile. `pick_profile_for_download` (the disk scan) and the attribution pass use it with a set of `(profile id, season)`, so a per-season profile takes one file for each season, and a second file of the same season stays unowned as an extra. This closes open point 1 of step 4.

Checked with real files and the real database, on a copy of the production snapshot: a series pointed at a scratch show folder with `Season 01/Trailers/A`, two files in `Season 02/Trailers/` and an empty `Season 03`, and `Series Trailers` per-season with search off. The disk scan records season 1 and season 2, gives one file of each season to the profile, and leaves the second season-2 file unowned. The satisfaction rule then gives seasons 1 and 2 satisfied by those files, and season 3 waiting for TMDB.

**Step 7 — done Dec 6, 2026.** API: `download` and `search` take an optional `season` query parameter. `check_profile_season` in `services/profiles.py` is the gate: a per-season profile needs a season from 1 to `season_count`, and any other profile takes no season (`ProfileSeasonError`, HTTP 409). A search for a season unit without `{season_number}` in the query is refused with 409. A batch download refuses a per-season profile, because it has no season for each series. The model refuses `per_season` on a movie profile. The setting update turns `per_season` off when the profile changes to Movies, clears `needs_review` when the person sets the kind, and turns Search YouTube and Always Search off when `per_season` goes on (`_search_off_for_seasons`, also on a full save). `MediaPendingProfile.seasons` lists the season rows (`MediaPendingSeason`). OpenAPI regenerated. UI: the profile list shows a Movies/Series badge, an "Each season" badge and a "Needs review" badge. The editor has the Media Type choice, the "Video For Each Season" toggle (series only), the needs-review note, the season search note and the per-season Plex note. The matrix shows a season sub-list under a per-season profile, and the profile row counts the seasons that need a video. The profile dialog of a manual search or download asks for a season when the profile is per-season. The known-video list marks a season video and offers it only to a per-season profile. The batch dialog does not offer a per-season profile.

Deviations:

1. **The create flow was broken, so it is new.** "Add New" opened the custom-filter dialog. That created only a filter, and then opened the profile page with the id of the filter. A small dialog now asks for the name and Movies or Series, creates the profile with an empty filter, and opens it.
2. **The setting endpoint stored the text 'true'.** `is_bool_field` and `is_int_field` were hand-kept lists. They did not have `for_movies` and `per_season`, and SQLite refused the text that the options control sends. Both checks now read the type of the field. This also fixes `retry_count`, which was not in the integer list. The real-app check found it: the tests passed `True`, not the text. `test_the_setting_endpoint_takes_the_text_the_ui_sends` covers it now.

Checked in the real app, built and served on port 7890, with a copy of the production snapshot (Arr URLs changed to a closed local port): a new Series profile, then per-season on (search goes off), search on again (the season search note shows), Movies (the toggle hides and per-season goes off). On a series with one season, the matrix shows the season row, which waits for TMDB. The dialog shows "Season 1" only for the per-season profile, and a movie gets no season choice. No console errors other than missing poster images in the scratch copy.

Open point: the season row says when Trailarr asks TMDB again from the TMDB state of the show. A season list that was never asked gets the same text. The refresh task asks for it at its next run.

**Step 8 — done Dec 6, 2026.** Presets: `services/profile_presets.py` holds three presets, served by `GET /trailerprofiles/presets`. The create dialog of the profile list shows them in a "Start From" choice, under the Movies/Series choice. The presets are "Compact 1080p" (H.264, AAC, MP4), "Original language" and "Extras pack". Export: `GET /trailerprofiles/{id}/export` gives `{"format": 1, "app_version": ..., "profile": {...}}`: every setting but the ids and `needs_review`, and the filter with tag names in place of tag ids. The editor has an "Export Profile" button that saves the JSON file. Import: `POST /trailerprofiles/import` (`services/profile_transfer.py`) refuses a file that is not an export or has an unknown `format`. It checks the whole profile before it writes, so a bad file creates no profile and no tag. It finds each tag by name or creates it, and reports the created tags and the fields it did not know. The profile list has an "Import" button, and a toast says what the import did.

Decisions from the maintainer (Dec 6, 2026):

1. **"Original language" is a new language mode, built in this step.** `TrailerProfile.language` takes `original`. `utils/languages.py` changes the language of the media item from the Arr (a name, such as 'Telugu') or Plex (a code) into an ISO 639-1 code. `effective_language`, `choose_candidates` and `upgrade_targets` in the resolver take `media_language`, and the satisfaction rule, the search and the upgrade pass `media.language`. The TMDB refresh changes `original` into the code of each item in `include_video_language`. An item whose language is not known takes any language. The model stores `Original` in any case as `original`. All 19 languages of the production snapshot (3813 items) map to a code. The preset also puts `{language}` in the search query.
2. **"Extras pack" is one Featurette profile**: TMDB only (Search YouTube off), in the type folder, with a maximum duration of 1200 seconds.

Deviations:

1. **A tags filter on a deleted tag stops the import.** A deleted tag has no name to export. Dropping the filter can make the profile match more, so the import says which filter to fix instead.
2. **An imported profile keeps its name.** Profile names are not unique, as with Duplicate Profile.
3. **Step 7 follow-up:** the season list in the matrix is now collapsed at first (`<details>`), as the Pitfalls section asks.

Checked in the real app on the scratch copy of the production snapshot: each preset creates a profile with its settings, an export downloads as `trailarr-profile-<name>.json` with no ids, the import of that file (renamed, with one unknown field) creates the same profile and the toast names the unknown field, a file that is not JSON and a file of format 7 show a clear error, and the season list opens on a click.

Open point: the refresh adds the original language of every item to `include_video_language` when any enabled profile asks for `original`, also for an item that the profile does not match. It costs no extra call.

**Step 9 — done Dec 6, 2026.** Startup line (R9): `warn_profiles_need_review` in `services/profiles.py` runs in the lifespan, after `optimize_database`. While a profile has `needs_review`, each start logs a warning that names the profiles and links `#movie-or-series`. Docs:

- New page `docs/user-guide/settings/profiles/seasons.md` (Season Trailers), in the nav after Settings.
- `profiles/index.md`: the `Movie or Series` section (`#movie-or-series`) with the upgrade classification and `Review a disabled profile`, plus the new create flow, `Presets` and `Export and Import`.
- `settings/general.md`: `Media Type`, `Video For Each Season`, a new profile starts disabled, and `Original language`.
- `settings/search.md` and `settings/file.md`: the `{season_number}` placeholder, and a note on search for season profiles.
- `filters.md`: `Is Movie` is a view field only. Tags work in a profile filter. `library/tags.md` says the same.
- `examples.md`: Examples 1, 2, 3 and 5 have no `Is Movie` filter. New Example 6 (tags) and Example 7 (season trailers).
- `library/media-details/index.md`, `getting-started/03-setup/profiles.md` and `troubleshooting/faq.md` (seasons, player support, `Needs review`).
- Release notes: a `v0.15.0` heading with `_TBD_`, led by the breaking change, linking #684. Roadmap: the Phase 10 text names presets, export/import and the original language. The ✅ comes with the release.

All 283 links with a page or an anchor in the changed pages resolve in the built site.

Deviations:

1. **A new profile starts disabled.** The step 7 dialog created an enabled profile with no filters, which matches every item of its kind, so the next task run would download for the whole library. The dialog now sends `enabled: false` and says so.
2. **The profile dialog of a media item offers only profiles of its kind.** It listed the other kind last, and the backend refused it with a 409. The known-video download menu filters the same way (`isOfItsKind` in `media-details.component.ts`).
3. **Stale lines fixed on the way:** the Duplicate and Advanced Editor tips in `profiles/index.md` named buttons that no longer exist.

Still to verify before the release (Verification section): a scratch series with 3 seasons and a real TMDB key gives 3 downloads in the right season folders, Plex and Jellyfin show them, and two task runs give no repeat download. This needs a TMDB key and real YouTube downloads, so the maintainer runs it or gives a key for a scratch run. Batch semantics, **answered Dec 6, 2026: keep the refusal.** A batch refuses a per-season profile; the Pitfalls idea "download all missing units" is dropped.
