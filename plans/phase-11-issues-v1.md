# Phase 11 — Issues Section + v1.0.0 Stabilization

**Status:** not started · **Release:** v1.0.0, target ~late January 2027 (moved from ~Dec 10, 2026 on Dec 6, 2026) · **Depends on:** everything.
**Refresh before execution.**

## Objective

One place that answers "what needs my attention and why" — computed from the same
sources the app acts on, so it can never disagree with behavior. Plus the v1.0.0
stabilization checklist.

## Design decisions (settled)

1. **Issues are COMPUTED, not stored.** Each feed derives live from existing data; the
   only stored state is per-issue **dismissals/snoozes** (small table keyed by a stable
   issue fingerprint: `kind:entity_id[:qualifier]`, with `snoozed_until` nullable).
   Computed-not-stored is the same facts-over-flags principle as the whole roadmap —
   an issue disappears the moment reality is fixed, no reconciliation code.
2. **Feeds (kind → source):**
   - `download-failing` — DownloadAttempt rows ≥3 attempts (last_error shown).
   - `no-candidates` — profiles in the `awaiting_tmdb` state: `search_youtube` off and no known video of their type (Phase 9 W3, `services/satisfaction.py`); per unit after Phase 10. Already skipped by the download task and re-asked by the refresh task; the feed only surfaces them.
   - `unmatched-monitored` — monitored media matching zero enabled profiles.
   - `unattributed-download` — profile_id=0 active rows (formalizes v0.9.9 banner).
   - `folder-not-writable` — (added Oct 21, 2026) a media folder that refused a write.
     v0.14.1 classifies `PermissionError`, `EROFS` and `ENOSPC` in the download path
     (`utils/error_classify.classify_folder_error`) and stores the folder and the fix on
     the attempt record. This issue reads those attempts; the Health page gets a sibling
     entry ("N media folders refused a write since <date>") from the same records. The
     Connection Doctor's permission probe checks the connection roots only, so a
     root-owned child folder (the Oct 21 production case: 133 of 282 series folders)
     passes it. The Issues badge in the nav is the nudge; no front-page banner.
   - `folder-unreachable` — files-scan disk-unavailable skips (the two TODO comments in
     the scan code are wired here), the Cleanup Task's empty-or-missing-folder skips
     (the TODO in `tasks/cleanup.py`, added in v0.14.2 for #733) + persistent
     health-report entries.
   - `missing-tmdb-id` — media where a profile with `search_youtube` off (any type) or a per-season profile matches, and tmdb_id is null.
   - `profile-needs-review` — Ph 10 classification disables + Ph 9 hacky-profile
     detections (`tasks/profile_nudge.py::nudge_extras_profiles()` is log-only and
     runs once; make it return the profiles and call it from the feed).
   - `user-video-failing` — USER-source MediaVideo candidates whose downloads keep
     failing (video deleted/blocked) — user intent is reported on, never discarded.
   - `video-unavailable` — (added Nov 6, 2026, #707; **revisit at execution, not
     settled**) a TMDB/ARR/SEARCH video that YouTube refuses for good: "not available
     in your country", removed, private. Today `utils/error_classify.is_video_unavailable`
     recognizes these wordings, but only the health test reads it. The resolver tries
     one candidate per run and rotates across runs (`trailer_search._last_tried_video_id`),
     so an item whose only TMDB trailer is geo-blocked retries it forever with backoff
     and stays in the Failing Downloads banner. The reporter could clear it only by
     unmonitoring the item. Decide: (a) remember the refusal per (media, video) — an
     automation-owned fact on the automation-owned row, e.g. `mediavideo.unavailable_at`
     + reason, with a TTL because a geo-block can lift — so the resolver skips that
     video and falls through to the next candidate or search; (b) a USER row is never
     marked or skipped silently (invariant #6), it stays `user-video-failing`; (c)
     dismiss/snooze from the Issues page also covers the Failing Downloads banner item.
3. **API:** `GET /issues` (grouped, counts, dismissal state) + dismiss/snooze endpoints.
   The v0.9.9 media-page banner generalizes: topnav badge with total count; new
   **Issues** page (sidenav) grouping by kind with per-item deep links (media details,
   profile editor) and actions (assign profile, dismiss, snooze 30d).
4. **Notifications:** issue transitions (new issue appeared) dispatch through the
   Apprise channels — new "Issues" pseudo-event-type subscription; batched like
   everything else (`#trailarr-issues` use case).
4b. **Issue-gated downloads (decided 2026-07-19, KR):** issues are inputs to the
   download engine, not just reports — media with a blocking pending issue is
   skipped by the download task until the issue resolves. Per-kind gating
   semantics (NOT "any issue blocks"):

   | Issue kind | Gates downloads for the media? |
   |---|---|
   | `folder-unreachable` | Yes — prevents writes into dead mounts (the storage-reachability skip shipped early, in v0.10.1 — this phase re-expresses it as issue-gating, same behavior) |
   | `unattributed-download` | **No** (amended Oct 7, 2026, Phase 9 execution). The Phase 9 plan asked for a download skip here (W4). It was not built: the scan now records every extras file, so a library with `Featurettes/` folders and no featurette profile would have stopped every trailer download. A same-type unclaimable file cannot coexist with a pending profile (the claim takes it), so the narrow gate is a no-op. The issue surfaces the file; it does not gate downloads. |
   | `download-failing` | No — backoff governs it; gating would deadlock its own resolution |
   | `unmatched-monitored` | Vacuous — nothing to download |
   | `missing-tmdb-id` | Only gates search-off demands, which already wait in `awaiting_tmdb` (Phase 9 W3); the feed adds nothing to the engine |
   | `profile-needs-review` | No — profile-scoped, not media-scoped |
   | `user-video-failing` | No — backoff + candidate fallback already handle it |

   Two invariants: (a) gating follows the FACT, never the dismissal — dismissing
   an issue silences notifications/badges but must not un-gate safety-relevant
   skips (a dismissed folder-unreachable must still block writes); (b) every
   gate surfaces as a reason in the Phase 3 matrix/pending endpoint — an
   engine skip the matrix can't explain violates "what you see is what the
   engine does" (W3 parity applies to gates too).
5. **Performance:** feeds computed on request with a short in-process cache (60s);
   heavy feeds (unmatched-monitored needs profile matching across the library) reuse
   the satisfaction helper and must stay <1s on 1,700 items — measure; precompute
   during the download task run if needed (it already walks the same data).

## v1.0.0 delight items (ship with the RC — small, high-joy)

- **Library coverage dashboard strip** on home: "N% of movies have trailers · M
  downloaded this month · K need attention (→ Issues)". Computed from existing
  stats + Issues counts; one component, no new endpoints beyond a stats extension.

  **A first slice of this shipped early, in v0.13.0** ([#618](https://github.com/nandyalu/trailarr/issues/618)):
  the media header shows `matched / total` for the current view, computed client-side
  from `combinedMedia` — no endpoint, no stored number. "Done" is defined there as
  **media with at least one active download**, and this strip must not contradict it.
  What this strip still owes: per-filter counts shown together rather than one at a
  time, the "downloaded this month" figure, and the Issues count. When Phase 10 lands
  season trailers, a show with 3 of 5 seasons is the case that decides whether the
  strip reports coverage more finely than "has a trailer" — the header counter stays
  at the simple definition either way.
- **In-UI trailer playback:** the `/api/v1/files/video` streaming endpoint (range
  support) already exists — verify whether media-details files view already plays
  trailers in-browser; if not, add click-to-play on download rows (native `<video>`,
  no player dependency). Single most joy-per-line-of-code feature available.

## v1.0.0 stabilization checklist (own milestone, after Issues ships in an RC)

- Migration gauntlet: fresh, v0.9.6, v0.9.9, each 0.1x → v1.0.0 on fixture DBs +
  config-dev copy.
- Perf pass on 1,700+ items: list load, scan cycle, download-task pass, Issues page.
- Docs audit: every settings page current, roadmap page rewritten as "delivered",
  README/index sync.
- Deprecation sweep: dead flags/env vars, commented-out code blocks from phases 2–10.
- API freeze note: declare /api/v1 stable at v1.0.0.
- Issue-tracker triage: close everything fixed along the way with release references
  (#591-class), label the remainder.

## Wargame

- W1. Issue storm on first upgrade (old library: hundreds of failing/unattributed):
  page groups + counts (not 500 rows); notifications batch to one summary.
- W2. Dismiss vs fix: dismissed issue whose reality resolves → fingerprint disappears;
  reappears later → dismissal persists? Decision: dismissal is per-fingerprint and
  permanent until "un-dismiss"; snooze is time-bound. Both listed under a "Dismissed"
  collapsible.
- W3. Feed disagreement with behavior = bug by definition — parity tests: every feed's
  fixture also asserts the corresponding behavior (e.g. unmatched-monitored media is
  indeed skipped by the download task).
- W4. Empty state: zero issues → celebratory empty page (this is the v1.0.0 trust
  moment — design it well).

## Docs to update

- **New Issues page docs** under `docs/user-guide/` (+ `mkdocs.yml` nav entry): every
  feed kind with its meaning and the fix it points to, dismiss vs snooze semantics
  (W2), the topnav badge, and the "zero issues" state.
- `docs/user-guide/settings/notifications.md` — the Issues event-type subscription
  (`#trailarr-issues` use case from the Apprise track's objective).
- `docs/troubleshooting/` — Issues absorbs several troubleshooting flows
  (unattributed downloads, folder-unreachable, failing downloads): cross-link
  common-issues/FAQ entries to the Issues page rather than duplicating diagnosis steps;
  prune entries the app now self-diagnoses.
- Delight items: coverage strip (home docs in `docs/user-guide/general/index.md`) and
  in-UI playback (media-details files section) if shipped.
- **v1.0.0 docs audit** (already in the stabilization checklist: "every settings page
  current, roadmap page rewritten as delivered, README/index sync") — explicitly
  include: `docs/llms.txt` full re-verification (commands, ports, links), a stale-claim
  grep for every term retired by Phases 2–10, and the getting-started flow walked
  end-to-end against a fresh v1.0.0 install.
- Release notes: the arc story (exit criteria); API freeze note (/api/v1 stable).

## Exit criteria

All feeds live + tested + linked-actions working; badge/count accurate; Apprise issues
channel demo; stabilization checklist complete (docs audit included); roadmap page
marked delivered; v1.0.0 release notes tell the whole arc's story.
