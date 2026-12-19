# Hygiene Backlog

Small, non-blocking cleanups. Fold each into whichever release touches the area anyway;
none justify their own release. Check items off with the release that shipped them.

- [x] **H1 — API error-handling standardization** — DONE (Phase 7 Stage B, ships in
  v0.12.0). Eighteen handlers caught every exception and answered 404 with `str(e)`.
  `api/v1/errors.py` now holds the mapping: a missing item is a 404, an exception whose
  message is written for the user keeps it (ConnectionError, ConnectionTimeoutError,
  InvalidResponseError, ItemExistsError, FolderNotFoundError, FolderPathEmptyError,
  ValueError), and anything else is logged with its traceback and answered with a line
  naming only the action. The spec documents the new 500s in its own commit — 18 added
  500s plus 2 previously-undocumented 404s, no removals.

  Two things worth keeping: "Connection refused" is the *answer* for Test Connection and
  the Connection Doctor, so those keep their message and their 400 — a blanket
  genericization would have broken the feature. And `except Exception` catches
  HTTPException too, so the mapper returns a deliberate one untouched; without that the
  406 from `update_yt_id` would have become a 500.

  The first attempt shipped a NameError: `connections.py` had no module-level logger,
  so every failing connection request returned a blank 500 and logged nothing — and the
  full suite passed, because no test walks those error paths. Found by driving the
  running app. `tests/api/test_error_wiring.py` now parses each module and checks that
  every name passed to the mapper resolves.
- [x] **H2 — Decorative SVG accessibility sweep** — DONE (ships in v0.11.0): 159
  decorative inline SVGs got `aria-hidden="true" focusable="false"`; three icon-only
  buttons gained aria-labels; two stale "Trailer Exists" labels renamed "Downloaded".
- [ ] **H3 — Older API endpoints marked deprecated** (`/media/all` etc.) — actually
  remove at v1.0.0 API freeze.
- [ ] **H4 — the test suite shares one database, and the order matters.** Phase 7
  mirrored the test tree but did not fix this, so the item stays open with a sharper
  description than "update all tests".

  `conftest.pytest_configure` builds one SQLite database for the whole session, and
  every test writes into it. A test that assumes an autoincrement id therefore depends
  on which test ran first. Moving files in Stage A reshuffled pytest's collection order
  and broke `test_connection.py`, which had hardcoded `CONN_ID_1 = 1`; the fix was to
  use the id `create()` returns.

  That was one instance. Any future move, rename or new test file reshuffles the order
  again, and the next instance will look like an unrelated failure. Phases 8 to 10 all
  add tables and tests.

  The fix is a per-test transaction that rolls back, or a fresh database per module.
  Either is a change to `conftest.py` and to the handful of tests that lean on shared
  state — `test_connection.py` notes which ones near the top.
- [x] **H5 — Duplicate `displayTitle` pipes** — DONE (ships in v0.11.0): merged into
  `helpers/display-title.pipe.ts` with a `fieldKey` mode (preserves casing, strips the
  `_at` suffix) so header output is unchanged; `media/pipes/` copy deleted.
- [x] **H6 — `read_all_raw`/`downloads_raw` raw-SQL endpoints** — RESOLVED as a
  settled design decision (July 2026), not a cleanup: raw endpoints stay raw. Data is
  validated when WRITTEN to the database, so re-validating and converting every row
  into typed Python objects at read time (for the frontend or external API consumers)
  would only add memory pressure and slow responses on large libraries — raw reads
  are deliberately the efficient list-scale path. Rationale documented in CLAUDE.md
  (Key Conventions); do not convert these to typed responses.
- [x] **H7 — Startup-fix module retirement** — DONE (Phase 3, ships v0.10.2):
  `startup_fixes.py` and its tests deleted with `fix_trailer_exists_flags`
  (justification recorded in `phase-03-dynamic-status.md`).
- [ ] **H8 — Scan TODO comments** ("once the planned Issues section exists…") in
  files-scan → wired and removed in Phase 11.
- [x] **H9 — `media.youtube_trailer_id` column retirement** — DONE (Phase 9, PR #701, ships in v0.14.0: migration `c3d8e5f9a2b1` backfills, rewrites saved filters to `has_videos`, drops the column). Original entry: once the MediaVideo table
  owns candidates (Phase 9 cleanup; UI "saved trailer id" field becomes a USER-source
  candidate). Scheduled: Phase 9 decision 9 drops the column (maintainer decision, Sep
  24, 2026). The steps are in `phase-09-video-types.md`.
- [x] **H11 — Release-fixture gauntlet caught up** — DONE (ships in v0.11.2): the
  ladder's rule-4 fixtures were missing for v0.11.0 and v0.11.1. Added
  `v0_11_0_columns_dropped.sql` (post-destructive-migration schema, migrated
  `has_downloads` filter) and `v0_11_1_plex_linked.sql` (Plex connection + path
  mappings, an Arr↔Plex linked show, and a poisoned library-root row with a
  misattributed trailer). The harness now takes per-fixture media counts and probes
  that a library-root row never captures media under it — verified to fail when the
  guard is removed.
- [ ] **H13 — `_is_path_safe` should use an allowlist** (`api/v1/files.py`). The
  cross-platform bugs are FIXED in v0.11.4; the design point is still open.

  Fixed in v0.11.4: the guard refused **every** path on Windows, because its depth
  check counted `/` characters and a Windows path has none — so a Windows direct
  install (shipped v0.11.1) could list a folder but could not play, read, rename or
  delete a trailer. The prefix match also refused real libraries at `/variable/media`
  or `/usr-data/media` for merely starting with an unsafe string, and a relative path
  was judged by wherever the process happened to be running. It now compares whole
  path components with `PurePath`, matches Windows system folders by name under the
  drive, counts components rather than slashes, and refuses relative paths outright.
  Covered by `tests/api/test_files_path_safety.py` (34 tests), which fail against the
  old implementation in 8 places.

  Still open: it remains a **denylist** of system folders. An allowlist built from the
  connection root folders (plus the log folder, which `/files/read` needs) would be
  stronger — Trailarr already knows where its media lives. `Path.resolve()` with
  `Path.is_relative_to()` is the tool. Kept out of the v0.11.4 patch on purpose: an
  allowlist can refuse a path that works today, which is not a change to make inside a
  release that is already in its PR.

  Also still open: `get_files_simple(path)` takes a caller path and lists it with **no
  check at all**. Applying the current guard there would break the folder browser,
  which legitimately lists shallow paths such as `/media/movies` that the depth
  heuristic refuses. Fix it together with the allowlist, which does not need a depth
  heuristic.

- [x] **H14 — retire the bracketed-id fallback in the log handler.** — DONE (ships in
  v0.13.1): the handler reads the media id only from `logger.media()`. The last line
  that used brackets (`record_new_trailer_download`) now passes the tag, and
  `test_log_message_safety.py` now rejects any bracketed id in a log message.

  The original entry: Every backend log
  line now passes the media id with `logger.media(id)`, so the fallback in
  `config/logs/db_handler.py` — take the first `[123]` in the message as the media id —
  only serves logs from libraries, and it is what linked seven lines to the wrong title
  before Phase 7 fixed them.

  Not removed yet on purpose: a line that has not been converted would lose its link
  with no fallback, and third-party logs would never link again. Revisit once the
  explicit tag has shipped in a release or two.
  `tests/test_log_message_safety.py` already forbids a bracketed non-media id, so the
  risk of a new wrong link is small; the remaining question is only what the fallback
  still earns.

- [x] **H15 — a failing batch delete tells the user twice.** — DONE (ships in v0.13.1):
  the batch loop catches the `HTTPException` of each item and goes on. One message per
  item, and a failed item no longer stops the batch (`tests/api/test_batch_update.py`).

  The original report: `batch_update_media` with the delete action calls the same code the delete endpoint uses, which broadcasts
  "Error deleting trailer!" on a failure. The batch handler then catches the same
  exception and broadcasts "Error updating Media!". The user sees both.

  Phase 7 kept it: Stage B does not change behavior. Pick one message when something
  else touches that handler.

- [ ] **H16 — `api/v1/media.py` still holds logic.** Phase 9 touched the router (search refusal, add-video type, manual assign type) and did NOT take this: the file grew with the Phase 9 changes, and the read handlers are unchanged. Phase 10 is the next chance. Stage B extracted the three
  heaviest handlers (delete trailers, set YouTube id, set monitoring) and the bulk
  monitor path, taking the file from 739 lines to 691. The read handlers still build
  their own filters and shape their own responses.

  Not urgent: what is left is closer to "parse, call, return" than the rest was. Do it
  when Phase 9 or 10 touches this router anyway.

- [x] **H17 — a register of strings that are contract, not prose.** — DONE (ships in
  v0.13.1): `tests/test_contract_strings.py` checks that both sides still hold the
  `Output::` markers, and that no message our download code raises matches a yt-dlp
  signature. The register below stays as the record.

  Phase 7 rewrote every log message, and three sets of strings had to be left alone because something
  reads them. They are recorded here so the next prose pass does not have to rediscover
  them, and so nobody "improves" one:

  - `exceptions.py` — the message of `ItemNotFoundError` is returned as the 404 detail
    and is asserted in tests. It is API, not prose.
  - The yt-dlp and FFmpeg failure text in `services/trailers/video_v2.py` — fed to
    `classify_ytdlp_error`, which matches fragments such as "please sign in" and
    "login required". A reword can make a message start matching a signature it does
    not match today, and change the reason the user is shown.
  - `"YT-DLP Output::"` and `"FFMPEG Output::"` — `config/logs/db_handler.py` matches
    these to move the tool output into the traceback column and replace the message.
    Rewording either puts a wall of ffmpeg output back on the Logs page.

  Worth turning into a test that asserts each string still exists.

- [x] **H18 — dead code with an expired removal note.** — DONE (ships in v0.13.1).
  `database/engine.py` carried a commented-out `manage_session` decorator under "Remove in v0.8.0!". The version is
  v0.12.0. Nothing references it. Delete it.

- [ ] **H19 — a service cannot schedule a task.** `_schedule_refresh` stayed in
  `api/v1/connections.py` during Stage B because it registers a job with the scheduler,
  and a service importing `tasks/` would invert the layering that stage had just
  established.

  That is fine while only a handler needs it. When a service needs to schedule work —
  Phase 8's TMDB refresh is the likely first — invert it the way the event listeners
  were inverted: `tasks/` registers a callable that `services/` can call, rather than
  `services/` importing `tasks/`.

- [ ] **H20 — the DEBUG log lines were not swept.** Stage C rewrote every line at INFO
  and above, which is what a user reads on the Logs page. The 144 DEBUG lines keep their
  old wording. They are for developers, and the effort went where it was read. Fold them
  in whenever a file is open for another reason.
- [x] **H21 — the download task and the pending view scan the library twice, separately.** — DONE (Dec 7, 2026), ships in v0.15.0. `pending.py` holds the one rule: `evaluate_media_work()` splits the units of one item into `to_act` (unsatisfied, not waiting for TMDB), `eligible` (not backing off) and `waiting`, and `scan_library()` runs it over every monitored item with the attempt rows and the known videos read once. The library preview, `media_awaiting_tmdb`, the failing-downloads banner, the scan of the download task (`_build_work_list`) and the check before each download (`_read_current_eligible_profiles`) all call it; `_filter_backoff_eligible` and `_evaluate_library` are gone. Checked on the showcase demo library: preview, scan and check agree with nothing to do (0/0/0, where the scan had proposed 8 waiting seasons) and with work (1 pending, 1 backing off: all three name the same item, and the task scan leaves out the item that backs off); the task now finishes in one sweep, not two. Original entry:
  `services/trailers/trailers/pending.py:compute_library_pending` and
  `services/trailers/trailers/missing.py` run the same scan — monitored media, enabled profiles,
  `find_matching_profiles`, `evaluate_satisfaction`, backoff — over the same rows.
  `pending.py`'s own docstring calls itself "exactly the download task's work list", and
  it already batches the attempt lookup that `missing.py` does per media. They agree
  today by coincidence, not by construction, and Phase 3 wrote `pending.py` to be THE
  single source of truth.

  Extract one generator yielding `(media, claims, unsatisfied, eligible)` and have both
  call it. The one real difference is writes: the download task applies claims, the
  pending view reports them and persists nothing — so the generator yields claims and
  lets the caller decide.

  After v0.11.5 there is a THIRD copy: the sweep design re-verifies each item against
  fresh data immediately before its download, which runs the same chain again inside
  `missing.py`. The scan and the re-verify must agree — a persistent disagreement makes
  the sweep loop propose work it then always skips (W13 in `fix-missing-trailer-scan.md`).
  The unconditional pair-consume keeps that draining, but one implementation is the real
  protection. This is a correctness item, not only a tidiness one.

  **Checked for v0.15.0 (Dec 7, 2026) on the showcase demo library**, with a per-season series profile: the preview (`compute_library_pending`) and the check before each download (`_read_current_eligible_profiles`) agree exactly (0 pending units). The task scan (`_build_work_list`) does not: it proposed 8 season units that wait for TMDB, because the scan does not drop `awaiting_tmdb` units and the preview does. The check before the download drops all 8, so nothing downloads in error and no pause is spent: the pause is inside `_process_single_media_item`, which a dropped unit never reaches. The cost on each run: one extra read (and a TMDB refresh when the list is stale) for each waiting item, one INFO line "waits for TMDB" for each waiting season, and a "skipped N profile items" total that counts these units. With per-season profiles, a large library can have many waiting seasons, so the INFO lines are the visible part. Not changed for v0.15.0. Options for the fix: drop `awaiting_tmdb` units in the scan too (then a new TMDB season video waits for the Refresh Video Lists task), or keep them and log the wait at DEBUG.

  **Log noise fixed in v0.15.0 (maintainer chose the second option, Dec 7, 2026):** the line for each waiting unit is DEBUG now, and the run ends with one INFO line with the total ("8 profile items wait for TMDB to list a video."). Checked with a real run in the demo container. The scan still proposes waiting units, so the item stays open: one shared scan for the three code paths is still the real fix.

  Deliberately NOT done in `fix-missing-trailer-scan.md` (v0.11.5): Phase 7 is the single
  big-churn release and it moves both files, so extracting before the reorg lands only
  buys a merge conflict. Do it after v0.12.0.

- [x] **H22 — `update_connection` answers 404 when the server refuses** — DONE (ships in
  v0.12.1). The handler passed `safe_status=404` to the error mapper, so a
  `ConnectionError` or a `ConnectionTimeoutError` raised by the probe inside
  `connection_service.update()` looked like a missing connection.
  `create_connection` uses 400 for the same failure, so the two disagreed.

  Phase 7 kept the 404 on purpose: `main` already answered 404 with `str(e)` there,
  Stage B changed no behavior, and the endpoint documents 404 and no 400 — so the fix
  is also a spec diff. Raised by Copilot on the v0.12.0 release PR
  ([#674](https://github.com/nandyalu/trailarr/pull/674)).

  Fixed in v0.12.1: the handler passes `safe_status=400`, and the spec documents the
  400 and renames the 404 to "Connection Not Found". The two cases were already
  separable — `connection_service.update()` reads the row before it probes, so a bad id
  raises `ItemNotFoundError` before any network call, and everything after that is the
  server answering. The frontend needed no change: it formats
  `Server Error (<status>): <detail>` and never branches on the status.

  The sibling handlers keep their 404. `run_connection_doctor` and
  `apply_doctor_mapping` report a connection problem inside the report they return
  rather than raising, so their safe path is a missing connection.

- [x] **H23 — `_request` throws away the message that `_process_response` chose.** —
  DONE (ships in v0.13.1): the three exceptions pass through before the broad `except`.
  Checked in the real app against a server that answers 401 and 403.

  The original report: `services/connections/arr/request_manager.py` calls `_process_response` inside the
  `async with session.request(...)` block, and the enclosing `except Exception` then
  replaces whatever it raised with `"Unable to connect to API. Check your connection."`

  So the per-status messages — "Unauthorized. Check that the API key for this
  connection is correct.", "Access restricted...", "Bad Gateway..." — never reach a
  caller that goes through `_request`. A user with a wrong API key is told to check
  the connection. Found while verifying H22 against the running app: a server that
  answers 401 gives the generic text, not the 401 text.

  The fix is to let the exceptions the method raises on purpose pass through, the way
  `api/v1/errors.py` lets an intentional `HTTPException` pass: re-raise
  `ConnectionError`, `ConnectionTimeoutError` and `InvalidResponseError` before the
  broad `except`. Kept out of v0.12.1 because it changes the text a user sees for
  every failing Arr request, which wants its own look at the messages.

- [x] **H24 — the `max_duration` check is never true.** — DONE (Phase 9, PR #701, ships in v0.14.0: `not 90 <= max <= 1200`, cap 1200, migration `9a1c4e7b2d30` clamps stored values; tests for 89/90/1200/1201 through `TrailerProfile.model_validate`). Original entry: scheduled Phase 9, decision 10.
  `database/models/trailerprofile.py` checks `if 90 > self.max_duration > 600:`. A
  chained comparison needs a value below 90 AND above 600, so the check never fails,
  and the API stores any value. Only the UI slider holds the 600 limit.

  Not fixed in a patch on purpose: the validator is on `_TrailerProfileBase`, so it also
  runs when a profile is READ. A fix without a migration makes a profile that the API
  saved with a large value unreadable. Phase 9 fixes the check, raises the cap to 1200
  (#686), and clamps stored values above 1200 in its migration. The Phase 9
  verification and exit criteria name it, so it cannot drop out.

- [x] **H10 — `VACUUM` for logs.db after the daily purge** — DONE (ships in v0.10.0):
  `delete_old_logs` now uses a single batch DELETE + conditional `VACUUM` on an
  autocommit connection (`vacuum_logs_db` in `config/logs/db_utils.py`). Verified at
  50k rows: 13.3 MB → 0.14 MB in 0.32s. trailarr.db VACUUM-after-migrations still
  lands with Phase 5.

  Changed in v0.13.1 (#687): the VACUUM runs only when at least 25% of logs.db is free
  pages (`VACUUM_MIN_FREE_RATIO`). The daily purge frees about 3% of the file, and a
  VACUUM in WAL mode wrote the full file twice for it. A TRUNCATE checkpoint now
  follows each VACUUM.

- [ ] **H25 — quiv follow-ups** (moved from the root `quiv_findings.md` on Oct 8, 2026;
  the done items stay ticked there). Each is small and independent; fold into whichever
  release fits. None blocks v0.14.0.
  - [x] **Drop the dummy `interval=86400.0` and `delay=1` on run-once tasks.** (DONE, ships in v0.15.2.) Since quiv
    1.0 the interval is optional for a run-once task and an omitted delay runs it at
    once. Sites: `tasks/schedules.py`, `tasks/api_refresh.py` (2), `tasks/download_trailers.py` (2).
  - **Send websocket broadcasts through `run_on_main`.** Handlers await
    `ws_manager.broadcast` on the worker's own loop (`services/trailers/trailer.py`,
    `tasks/api_refresh.py`, `services/trailers/trailers/missing.py`). It has not failed,
    but it is the cross-loop use `run_on_main` exists for.
  - **Return real errors from the task endpoints.** `api/v1/tasks.py` wraps pause,
    resume and cancel in `except Exception: return False`. Catch `TaskNotFoundError`
    (404) and `TaskNotActiveError`/`TaskRunningError`/`JobNotFoundError` (409) so the UI
    can say why; the frontend expects a bool today, so it changes with it.
  - **Use the quiv features the tasks do not use.** A whole-job `timeout` on Download
    Missing Trailers and Cleanup, `max_retries` with backoff on Arr Data Refresh and
    Image Refresh, `stats()` for the tasks page header.
  - **Report the result of HTTP-triggered one-shots** with `scheduler.await_task()`
    (`api/v1/media.py` download and search, `api/v1/connections.py` refresh), or return
    the `task_id` and let the UI watch the jobs list.
  - **End-to-end scheduler tests** against a real `Quiv()`: the listeners, `/tasks` and
    `/jobs`, `reschedule_task`, `ensure_plex_trailer_refresh_scheduled`, the lifespan,
    cancellation. `wait_for_task()` makes each a short test.
  - [x] **The scheduler's temp database outlived every interpreter without a lifespan**
    (found Oct 21, 2026 by a quiv-side review; 173 `quiv_*.db` files sat in `/tmp`).
    Fixed the same day: `tasks.shutdown_scheduler()` stops quiv once, from the lifespan
    or from an `atexit` hook, and `tests/conftest.py` calls it before the data folder
    goes away. Two asks for quiv remain on its side: `shutdown()` is not idempotent (a
    second call raises `no such table: quiv_job` and recreates the file), and a
    `weakref.finalize`/`atexit` fallback in `QuivBase.__init__` would cover every user.
  - **When quiv 1.4.0 ships:** scheduler liveness in the health check
    (`scheduler.is_running`); `get_all_tasks(task_name=..., include_run_once=True)` in
    place of the name scan in `ensure_plex_trailer_refresh_scheduled`;
    `run_task_immediately(task_id, after_current=True)` so the run button works on a
    running task; compare quiv's "Running in a container" page with the install docs.
  - **Consider `executor="process"` for Download Missing Trailers** so a stuck ffmpeg
    can be killed without a container restart; the `TASK_REGISTRY` handlers are
    importable by name already.

- [x] **H26 — the rest of the large-library profile ([#732](https://github.com/nandyalu/trailarr/issues/732)).** — DONE (Dec 19, 2026), ships in v0.15.2. v0.14.2 shipped suggestions 1 and 2. This release ships the other items, measured on a synthetic library of 88,000 movies and 44,000 downloads:
  - **Suggestion 3:** `create_or_update_bulk` and `plex_create_or_update_bulk` do not load the downloads, and they read each row before the commit expires it. The `downloads` of the returned `MediaRead` is always empty. An Arr chunk of 100 items takes 50 ms, not 77 ms.
  - **Suggestion 4:** `create_skip_event_if_not_exists` looks for the event without the write lock, and looks again under the lock before it writes. During a Plex refresh, 2,172 skips run each second, not 8.5.
  - **Suggestion 5:** the Plex pass does not build maps of the full library. One query loads only the rows that can match the chunk (the folder, its parents, the txdb id). A cache for the full pass was rejected, because another task can change a row during the pass. A chunk takes 105 ms, not 343 ms, and a chunk with no exact folder match takes 61 ms, not 2,337 ms. The old and the new code gave the same result for 6,000 random items.
  - **`PUT /task-configs`** runs `reschedule_task` in a thread, so a wait for the lock does not block the API. Other `async` handlers that write to the database still wait on the event loop. The shorter locks make that wait short.
- [x] **H27 — downloads run one at a time across jobs ([#762](https://github.com/nandyalu/trailarr/issues/762)).** — DONE (Dec 4, 2026), ✅ shipped in v0.14.5 (Dec 5, 2026): `download_slot` in `services/trailers/inflight.py` is a `threading.Lock` that `download_trailer` holds around yt-dlp, ffprobe, and the silence pass; a waiting download is `queued` in the registry and the API, and the UI shows a clock icon. Checked on a real backend: 3 manual downloads gave 1 downloading and 2 queued, and a stop of a queued job ended it at once. Not changed: the pause between downloads is still per job, so two jobs can take turns without a pause.
  Each manual download is its own quiv job, and up to 10 run at the same time (the
  default `pool_size`). One download needs about 350 MB for yt-dlp and Deno, so six
  parallel downloads went over a 1 GiB limit, and the OOM killer stopped Trailarr. The
  pause between downloads applies only inside one job. Fix: one process-wide lock that a
  download takes before yt-dlp starts, for the scheduled task, a batch and a single
  download. The larger part is the UI: a waiting download shows as queued, not as
  downloading. Ships in v0.14.5.
- [x] **H28 — the update check reported a newer version when the build is newer than the release.** Found while recording the showcase video (Dec 6, 2026). DONE, ships in v0.15.0. `services/updates/docker_check.py` compared the two versions with `!=`. `is_newer()` now compares the numbers of the versions ("v0.14.5", "2026.12.06.232415"), and falls back to `!=` only when a version has text, such as "0.6.0-beta" or a nightly build name. The yt-dlp check uses the same function. Checked against the real GitHub API in the demo container: a 0.15.0 build against v0.14.5 is up to date.
- [x] **H29 — `GET /api/v1/tasks/<id>` answered 500 for an unknown task id.** Found while recording the showcase video (Dec 6, 2026). DONE, ships in v0.15.0. `get_task` and `get_job` in `api/v1/tasks.py` catch `TaskNotFoundError` and `JobNotFoundError` and answer 404, and the spec documents the two 404s. The pause, resume and cancel handlers still answer `false` for any error (see H25).
- [x] **H30 — a page reload partway through the setup guide skipped the rest of it.** Found while recording the showcase video (Dec 6, 2026). DONE, ships in v0.15.0. `status()` calls `mark_existing_installation()`, which took the first connection (added in step 2) as proof of an upgrade and set `setup_completed`. New setting `SETUP_GUIDE_OPEN`: Trailarr sets it once when it finds an empty installation, and `mark_existing_installation()` then leaves the guide open until the user finishes or skips it. An upgrade never gets the flag, so wargame C1 still holds. Also: `/setup` now opens at any time (Settings > About links to it), and the Add Connection page goes back to the guide after Save or Cancel when the guide opened it.
- [x] **H31 — the downloads of a per-season profile looked the same on the media details page.** Found while recording the showcase video (Dec 6, 2026). DONE, ships in v0.15.0. Five season trailers had the same file name and no season. The list now shows a "Season N" badge ("Specials" for season 0) and sorts the downloads by season.
- [x] **H32 — Home said "No media items found matching the selected filter" right after setup.** Found while recording the showcase video (Dec 6, 2026). DONE, ships in v0.15.0. Home lists only media that has a trailer, so a new library with no trailers yet showed a filter message with no filter set. Home now says that no trailers are downloaded yet, that Trailarr downloads them in the background with a short wait between them, and links to Movies and Series.
