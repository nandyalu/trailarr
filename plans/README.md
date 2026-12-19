# Trailarr Roadmap to v1.0.0 — Execution Plans

This directory contains the **per-phase execution plans** for the roadmap published at
`docs/references/roadmap.md`. The roadmap page is the user-facing summary; these files are
the engineering plans. They are written to be executed by someone (or some model) with no
prior context beyond this repository.

## How to execute a phase

1. Read this README fully, then the phase file. Do not start a phase whose
   **Preconditions** are not met.
2. **Design decisions in each plan are settled** — do not relitigate them mid-execution.
   If reality contradicts a decision (an API changed, a file no longer exists), stop and
   surface it rather than improvising.
3. Work in the order given in **Execution steps**. Steps are ordered to keep the app
   releasable at every commit.
4. The **Wargame** section lists scenarios that WILL happen in real libraries. Every one
   must have a deliberate answer in code or tests before the phase exits.
5. Run the full **Verification protocol** — backend tests, frontend tests, AND the
   real-app checks. `npm run build`/pytest alone is never sufficient
   (see CLAUDE.md → "Verifying Frontend Changes End-to-End").
6. Execute the phase's **Docs to update** section (see "Docs rule" below) — docs ship
   in the same release as the behavior change, never afterwards.
7. Update the phase file's **Status** line, the release notes
   (`docs/release-notes/2026.md`), and `docs/references/roadmap.md` if
   dates or content shifted. Regenerate OpenAPI (`uv run python ./export_openapi.py` from
   `backend/`) after any API change. Run `graphify update .` after code changes.

## Docs rule (every phase)

Every phase plan carries a **Docs to update** section: the doc pages its changes touch,
with enough context to update them accurately. Execute it as part of the phase, in the
same PR/release — v0.10.0 shipped with docs still describing the pre-Phase-2 engine
(Stop Monitoring as the multi-trailer mechanism, "Trailarr will not download multiple
trailers automatically", no mention of backoff); a follow-up audit had to fix seven
pages. This rule exists so that never happens again.

Standard checklist, in addition to each phase's listed pages:

- **Stale-claim grep, not just new pages:** grep `docs/` for the feature's old terms
  (Phase 2 example: `Stop Monitoring`, `trailer_exists`, `stop monitoring`) — docs rot
  comes from old sentences, not missing ones. FAQ and troubleshooting pages are the
  most frequent offenders.
- **Release notes** (`docs/release-notes/2026.md`) — every user-visible change,
  including the caveats the phase's Wargame section flags for release-noting.
- **`docs/references/roadmap.md`** — phase status/dates.
- **`docs/llms.txt`** — update whenever install steps, CLI commands, ports, config
  paths, or the setup flow change (it inlines those facts for AI assistants; a stale
  llms.txt is worse than none).
- **Version badges:** mark changed sections with
  `{{ version_badge("add"|"upd", "<version>") }}`.
- **Formatting:** docs prose is single-line paragraphs (no hard wrapping — zensical);
  verify with `uv run --project backend zensical build` and spot-check rendered HTML.

## Testbed assets

- `config-dev/` (gitignored) — a copy of the maintainer's real ~1,700-title library
  config/DB. THE wargaming asset: run migrations + tasks against a copy of it before
  declaring any data-touching phase done. Never write to it directly — copy it first.
- Scratch verification pattern: create a temp `APP_DATA_DIR`, run
  `uv run alembic upgrade head` (seeds 2 default profiles), seed rows via the app's own
  managers, boot `uvicorn main:trailarr_api`, drive with headless Chromium (playwright via
  `NODE_PATH=/home/kr/.hermes/hermes-agent/node_modules node <script>.cjs`).
- The startup pass ("Attribute Trailer Downloads") fires at +60s; disk scan at +480s;
  download task at +900s. Time your verification windows accordingly.

## Release ladder (estimates as of September 24, 2026)

| Release | Phase | Content | Target | Bake before next |
|---|---|---|---|---|
| v0.9.9 | 1 | Download↔profile attribution + manual assign + heal | ✅ shipped Jul 2026 | ✅ done |
| v0.10.0 | 2 | Downloads-driven download engine + Apprise notifications | ✅ shipped Jul 19, 2026 | ✅ done |
| v0.10.2 | 3+4 | Dynamic status + monitor becomes user intent | ✅ shipped Jul 30, 2026 | ✅ done |
| v0.11.0 | 5 | Drop trailer_exists/status columns, filter migration | ✅ shipped Aug 9, 2026 | ✅ done |
| v0.11.1 | — | Unplanned fixes (Plex-only removal cleanup, Windows install, yt-dlp/Deno) | ✅ shipped Aug 11, 2026 | — |
| v0.11.2 | — | Unplanned fixes (Plex library-root folder match, local-timezone dates) + Create Missing Folders | ✅ shipped Aug 15, 2026 | — |
| v0.11.3 | 6 | Downloads/files custom-filter family (views) + Plex metadata-refresh fix | ✅ shipped Aug 21, 2026 | ~2 weeks |
| v0.11.4 | — | Onboarding track A+B (Connection Doctor, Health page, cookies) + Safari dialog fix | ✅ shipped Aug 29, 2026 | — |
| v0.11.5 | — | Faster missing-trailer scans (`fix-missing-trailer-scan.md`) + Windows install fixes | ✅ shipped Sep 3, 2026 | — |
| v0.12.0 | 7 | Backend reorganization (api/services/database/tasks) | ✅ shipped Sep 10, 2026 | ✅ done |
| v0.12.1 | — | Refresh tasks, health checks, calmer notifications (H22) | ✅ shipped Sep 12, 2026 | — |
| v0.13.0 | 8 | TMDB integration (media-videos candidates table) + onboarding C + filter counts (#618) + backup retention (E1, #681) | ✅ shipped Sep 24, 2026 | ~4 weeks |
| v0.13.1 | — | Upgrade To TMDB Trailer (`track-tmdb-upgrade.md`) + failing-downloads view + scheduler worker-slot fix (quiv#86) + logs WAL fix | ✅ shipped Oct 4, 2026 | — |
| v0.14.0 | 9 | Video types (trailer/teaser/clip/featurette…) + trailer fields in the Expanded/Table views + dependency security fixes | ✅ shipped Oct 20, 2026 | ~4 weeks |
| v0.14.1 | — | Unplanned fixes (a refused folder write, Remove Silence timestamps #725) + Apprise 2, FastAPI 0.162, quiv 1.4.0, and the Pillow 13 and Brotli security fixes | ✅ shipped Oct 29, 2026 | — |
| v0.14.2 | — | Unplanned fixes: Cleanup keeps trailers on an unmounted share and restores returned files (#733), lookup indexes for large libraries (#732, partly), 128-char API keys (#734), `{tmdb_id}`/`{tvdb_id}` placeholders (#735), Remove Silence trim fixes (#741, #742) + quiv 1.5.0 | ✅ shipped Nov 5, 2026 | — |
| v0.14.3 | — | Unplanned fixes: TMDB badge, a banner that reaches the unmonitored items of an older library for `Upgrade To TMDB`, monitor button and profile order on the media details page (#707), a TMDB video is not re-added as a user video, a failed copy no longer leaves an empty trailer (#705), a stop ends the pause between downloads (#753), Remove Silence skips the video decode (#761) + Apprise 2.2, FastAPI 0.165, Angular 22.3 | ✅ shipped Dec 1, 2026 | — |
| v0.14.4 | — | Media tags, Stage 1 (#491), a `{video_name}` placeholder (#763), H.265 MP4 tagged as `hvc1` for Apple players (#760), a known video with a bad id can be removed + yt-dlp 2026.11.23, Apprise 2.3, SQLModel 0.0.50, bcrypt 5.1 | ✅ shipped Dec 3, 2026 | — |
| v0.14.5 | — | Downloads run one at a time across jobs, and a waiting download shows as `Queued` (#762, H27) | ✅ shipped Dec 5, 2026 | — |
| v0.15.0 | 10 | Movie/Series profiles + season trailers (+ profile presets, tags in profile filters, `UMASK` #781, official TMDB trailer first #780) | ✅ shipped Dec 10, 2026 | — |
| v0.15.1 | — | Unplanned fixes: ffprobe output is read as UTF-8 on Windows (#795), a failed yt-dlp update shows in the log, `Trailer Language` moves to General + the uv 0.14 option change, yt-dlp 2026.12.12, FastAPI 0.168.1 and Angular 22.3.4 | ✅ shipped Dec 19, 2026 | — |
| v1.0.0 | 11 | Issues section + delight items + stabilization | ~late January 2027 | — |

**Patch releases do not carry phases.** v0.11.1 and v0.11.2 are fix-only releases that
came out of real-library bug reports, so Phase 6 moved from v0.11.1 to v0.11.3. Expect
this to repeat: when a fix release takes the next patch number, the pending phase moves
down the ladder instead of being folded into the fix release. v0.11.4 carries no phase
either: it ships the parallel Onboarding track (milestones A+B), which was never on the
phase ladder.

**Timeline reassessment (Aug 11, 2026):** Phase 5 shipped ~3 weeks ahead of its Sep 2026
target, so every later phase pulls in by ~1 month against the July estimates. v1.0.0
moves from Mar–Apr 2027 to Mar 2027 — one month of the gain is deliberately held back as
buffer for the December slowdown (Phase 9 spans Dec–Jan) rather than being spent.

**Status update (Sep 24, 2026):** Phase 7 shipped about a month ahead of its Oct target
(v0.12.0, Sep 10), and Phase 8 shipped about six weeks ahead of its Nov target (v0.13.0,
Sep 24).

**Re-dated (Sep 24, 2026):** the maintainer pulled Phases 9–11 in. Each phase release
now comes 3–4 weeks after the one before it. The size of the phase sets the gap:

- **Phase 9 — 4 weeks (~Oct 22).** A medium phase, but the Sep 24 refresh added work
  (fixtures, wargame W6, open decisions). Phase 8 also needs its full ~3–4 week bake.
- **Phase 10 — 4 weeks (~early January 2027; moved from Nov 19 on Dec 1, 2026, and from December on Dec 6, 2026).** The largest phase, and the one release with a
  breaking change.
- **Phase 11 — 3 weeks (~late January 2027; moved from Dec 10 on Dec 6, 2026).** Its feeds are computed from data that already
  exists. It needs no large schema change.

v1.0.0 moves from Mar 2027 to Dec 2026. The Aug 11 buffer for December is spent.

**Re-dated (Dec 6, 2026):** Phase 10 had not started by Dec 6, after the fix releases v0.14.1–v0.14.5. At the same phase lengths, v0.15.0 moves to ~early January 2027 and v1.0.0 to ~late January 2027.

**The bake is the time before the next phase ships, not before work on it starts.** Work
on the next phase continues on `dev` while the last release bakes, as Phase 8 did while
Phase 7 baked. Bug reports from the bake go into patch releases first. A phase that finds
a release blocker in the bake moves its date. The gap never shrinks to make a date.

**Parallel tracks alongside the phases:** Onboarding & Diagnostics
(`track-onboarding-diagnostics.md`) and Media Tags (`track-tags.md`). Neither displaces a
phase; both ride releases that are already going out.

**Parallel track — Onboarding & Diagnostics** (`track-onboarding-diagnostics.md`):
Connection Doctor + Health page + cookies UI (milestones A+B) shipped in v0.11.4
(PR #658). The first-run guided setup (C) and the backup retention fix (E1) shipped in
v0.13.0. The diagnostics bundle (D) fits any release; the Backups UI (E2) goes with or
after D. Library-wide **preview mode**
shipped with Phase 3 (v0.10.2).

Rules of the ladder:

- **Additive migrations only until Phase 5**; Phase 5 is the first destructive-migration
  release; Phase 7 is the single big-churn (zero-behavior-change) release. Phase 9 is
  the second destructive release: it drops `media.youtube_trailer_id` (hygiene H9,
  maintainer decision Sep 24, 2026). It follows the Phase 5 pattern: backfill first,
  migrate saved filters, log every filter it rewrites or deletes, then drop.
- Every phase defaults to current behavior (no key → old search; new columns defaulted;
  new options off) — users never *need* to act to stay working.
- Phases 8–11 plans reference **post-reorg paths** (`services/…`, `database/…`). If the
  reorg slips, translate paths back via the move map in `phase-07-backend-reorg.md`.

## Upgrade-safety rules (version skips are normal, plan for them)

Users routinely jump multiple releases (e.g. v0.9.8 → v0.11.0). Schema is skip-safe by
construction (Alembic runs the whole chain sequentially); these rules keep DATA fixes
skip-safe too:

1. **One-shot fixes are migrations; reconciliation is startup passes.** If a data fix
   should run exactly once, write it as an Alembic data migration. App-code startup
   passes are reserved for idempotent reconciliation that is valid to re-run forever.
2. **A startup pass may only be deleted when** no later code depends on its effect, OR
   its effect is converted to a data migration in the same release that deletes it.
   Record the justification in the deleting phase's plan.
3. **Startup-pass registry (built in Phase 2):** passes register with a name and
   dependency order; completion is recorded in the DB (name, app version, timestamp);
   unrecorded passes run in order at boot BEFORE scheduled tasks; dependent tasks gate
   on their required passes. A version-skipper simply runs every missed pass on first
   boot. The registry doubles as the upgrade audit trail (feeds the diagnostics bundle).
4. **Release-fixture gauntlet:** keep small fixture DBs in
   `backend/tests/fixtures/dbs/` (starting with a v0.9.6-era and a v0.9.9 fixture); a
   shared test harness runs `alembic upgrade head` + all startup passes from EVERY
   fixture and asserts core invariants. Every phase's verification includes the
   gauntlet.
   **Add a fixture when a release changes the SCHEMA or introduces a new DATA SHAPE** —
   not on every release number. Two fixtures with the same Alembic head test the same
   migration path twice and only slow the gauntlet. v0.11.2 added no migration and no
   new row shape, so it has no fixture. v0.11.3 has one because Phase 6 introduced
   saved filters whose `filter_by` names a virtual field with no matching media column
   (`v0_11_3_download_filters.sql`).
5. **Downgrade guard:** on boot, if the DB's Alembic revision is unknown to (ahead of)
   the running app, refuse to start with a clear message pointing at the pre-upgrade
   backup — never crash confusingly on a newer schema.

## A green suite does not mean the code runs

Phase 7 shipped three bugs past a fully green suite, and found each one by driving the
running app or by reading the diff — never by testing. They share a shape: **a line that
only runs when something goes wrong is invisible to a passing test run.**

- `connections.py` had no module-level logger, so every *failing* connection request
  answered a bare 500 and logged nothing.
- A log message read `ProbeStatus.FAIL`, which does not exist, on the line that ends
  every Connection Doctor run.
- A log message read `media.title` on a `MediaImage`, which has no title, in the image
  refresh that runs over the whole library every six hours.

Each is now covered by a test that **reads the code** rather than running it
(`tests/api/test_error_wiring.py`, `tests/test_log_message_safety.py`,
`tests/test_layering.py`). When a phase adds error paths — and every phase does — either
walk them in a real run, or write a test that inspects them. Do not take a green suite as
evidence that a handler's `except` block works.

The same applies to the app itself. Boot it, log in, and drive the pages a change
touches. Phase 7 found the missing logger that way, and the v0.11.4 path-guard bug in
the release before it.

## Cross-phase invariants

1. `PYTHONPATH=backend uv run python -m pytest tests/` green at every commit.
2. `npm run test` + `npm run build` green at every commit that touches frontend.
3. A media item is never downloaded for a profile that already has an active
   (`file_exists=True`) download for it — from Phase 2 onward this is THE core invariant;
   any regression is a release blocker.
4. `monitor` is written by exactly: user actions, media-creation defaults, and (until
   Phase 4 removes them) the legacy sync/download paths. Nothing new may write it.
5. OpenAPI spec (`docs/references/api-docs/openapi.json`) is regenerated whenever
   `api/` changes; for Phase 7 (reorg) the spec must be **byte-identical** before/after.
6. **Automation may only write what automation owns.** Every piece of state has exactly
   one writer class: Arr/Plex syncs write sync-derived facts (ARR-source video rows,
   `arr_monitored`, media metadata), the TMDB refresh writes/prunes TMDB-source rows,
   search writes SEARCH rows, files scan writes disk-derived facts — and **user-owned
   state (the `monitor` flag after Phase 4, USER-source video candidates, manually
   assigned download profiles, dismissals) is never written, relabeled, or deleted by
   any background task**, only reported on (e.g. a failing USER video becomes an Issue,
   not a deletion). When a phase is tempted to have automation "fix" user state for
   convenience, that is a design bug — the pre-roadmap monitor flag is the cautionary
   tale. Applies in reverse too: user actions don't silently rewrite automation-owned
   facts; they express intent through user-owned fields.

## File index

- `phase-01-attribution.md` — DONE (v0.9.9); kept as reference for patterns/conventions.
- `phase-02-downloads-engine.md` — DONE (v0.10.0, Jul 19 2026).
- `track-apprise-notifications.md` — DONE (shipped with v0.10.0).
- `track-onboarding-diagnostics.md` — parallel track: A+B (Connection Doctor, Health
  page, cookies UI) DONE (v0.11.4); C (first-run guided setup) and E1 (backup
  retention, #681) DONE (v0.13.0, Sep 24 2026); D (diagnostics bundle) and E2 (Backups
  UI) not started.
- `track-tags.md` — parallel track: media tags. Stage 1 (tags + view filters + bulk
  tag/untag) built Dec 1, 2026, ✅ shipped in v0.14.4 (Dec 3, 2026); Stage 2 (tags in profile filters) ✅ shipped with Phase 10 in v0.15.0 (Dec 10, 2026).
- `track-tmdb-upgrade.md` — parallel track: profile setting `Upgrade To TMDB Trailer`
  (+ `Delete Replaced Trailer`) to rebuild an existing library with TMDB trailers.
  DONE (v0.13.1, Oct 4 2026, PR #696). Phase 9 made its match type-aware
  (`upgrade_targets` keeps the profile's type).
- `phase-03-dynamic-status.md` — DONE (v0.10.2, Jul 30 2026, with Phase 4).
- `phase-04-monitor-intent.md` — DONE (v0.10.2, Jul 30 2026, with Phase 3).
- `phase-05-drop-columns.md` — DONE (v0.11.0, Aug 9 2026); baking ~2 weeks (to ~Aug 23)
  — watch for filter-migration and has_downloads reports before starting Phase 6.
- `phase-06-view-filters.md` — DONE (v0.11.3, Aug 21 2026).
- `phase-07-backend-reorg.md` — DONE (v0.12.0, Sep 10 2026). Three stages: A (pure moves, `core/` retired), B (thin the API
  layer, database layer made standalone, hygiene H1), C (STE100 sweep, every module
  documented). 1594 tests, Docker builds, real-library boot clean. Read its verification
  section before Phase 8 — it records three bugs a green suite could not catch.
- `phase-08-tmdb.md` — DONE (v0.13.0, Sep 24 2026, PR #682). Closed #511. Baking
  ~3–4 weeks before Phase 9 — watch for TMDB-key, `Trailer Language` and Known-videos
  reports.
- `phase-09-video-types.md` — DONE (v0.14.0, Oct 20 2026, PR #710). Closed #686. Built
  Oct 7–8, 2026 on `feat/phase9-video-types` (PR #701), with quiv 1.3.0. Baking ~4 weeks
  before Phase 10. Read its "Execution notes": decision 5 amended (the
  `search_youtube` flag), W4 gate not built, W3 built as the `awaiting_tmdb` state,
  priority docs corrected (lowest number first). Amended Oct 1, 2026: decision 11 adds
  the trailer fields to the Expanded and Table views, from one field registry.
- `phase-10-media-types-seasons.md` — ✅ shipped in v0.15.0 (Dec 10, 2026, PR #787). Carried Tags Stage 2.
- `phase-11-issues-v1.md`
- `fix-missing-trailer-scan.md` — DONE (v0.11.5, PR #666, merged Sep 3 2026). Removes
  the per-download library rescan in `download_missing_trailers` and the N+1 lazy load in
  `read_all_generator`. Supersedes the keyset-cursor approach in PR #666. Ships before
  Phase 7, so the reorg branch rebases it across the move map.
- `hygiene-backlog.md` — small non-blocking cleanups; fold into whichever release fits.
- `post-v1-backlog.md` — post-v1.0 ideas + deliberate deferrals with revisit triggers
  (Arr webhooks with auto-registration is the headline item).
