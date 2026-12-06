import {DatePipe} from '@angular/common';
import {ChangeDetectionStrategy, Component, computed, inject} from '@angular/core';
import {RouterLink} from '@angular/router';
import {MediaPendingProfile, MediaPendingSeason} from 'src/app/models/pending';
import {videoTypeLabel} from 'src/app/models/trailerprofile';
import {MediaService} from 'src/app/services/media.service';
import {ProfileService} from 'src/app/services/profile.service';

/** Per-profile download matrix (Phase 3): renders GET /media/{id}/pending —
 * which profiles match this item, which are satisfied by which download,
 * which are pending or backing off. Same satisfaction rule as the download
 * task, so this section and the engine can never disagree. */
/** A profile row, or one season row of a per-season profile. */
type Row = MediaPendingProfile | MediaPendingSeason;

@Component({
  selector: 'media-pending',
  imports: [DatePipe, RouterLink],
  templateUrl: './pending.component.html',
  styleUrl: './pending.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PendingComponent {
  private readonly mediaService = inject(MediaService);
  private readonly profileService = inject(ProfileService);

  /** The type of video a row is about (Phase 9): the type of the download
   * that satisfies the profile, or else the type the profile downloads. A
   * download or profile with no stored type is a trailer. */
  protected typeLabel(profile: MediaPendingProfile): string {
    const download = profile.satisfied_by
      ? (this.mediaService.selectedMedia()?.downloads ?? []).find((d) => d.id === profile.satisfied_by)
      : undefined;
    if (download) {
      return videoTypeLabel(download.video_type || 'trailer');
    }
    const stored = this.profileService.allProfiles.value().find((p) => p.id === profile.profile_id);
    return videoTypeLabel(stored?.video_type || 'trailer');
  }

  protected readonly pendingView = computed(() => this.mediaService.mediaPendingResource.value());
  protected readonly profiles = computed(() => this.pendingView()?.profiles ?? []);
  protected readonly isMonitored = computed(() => this.pendingView()?.monitor ?? true);

  /** Why an upgrade profile keeps its trailer while TMDB lists nothing for it,
   * or why a pending row waits. Four cases read differently, and the page
   * says which. `kept` is false when there is no video to keep. */
  protected awaitingDetail(kept = true): string {
    const view = this.pendingView();
    if (view && !view.has_tmdb_id) {
      return 'TMDB cannot be asked for a better one: this item has no TMDB id';
    }
    // The Refresh Video Lists task and the download task skip an item that
    // is not monitored. Saying that they will ask TMDB about it is false (#707).
    if (view && !view.monitor) {
      return 'This item is not monitored, so Trailarr does not ask TMDB about it and the TMDB upgrade skips it. Turn on monitoring to let the upgrade check it';
    }
    if (view && !view.tmdb_asked) {
      // The task asks about at most 200 items in one run, so it is not
      // always the next run.
      return 'Trailarr has not asked TMDB about this item yet. The Refresh Video Lists task asks about it';
    }
    const stays = kept ? ', so it stays' : '';
    return `TMDB lists no video that the profile can use${stays}. Trailarr asks TMDB again every 7 days`;
  }

  /** The detail of a per-season profile row: how many seasons still need a
   * video. Each season row says why. Empty for any other row. */
  protected seasonSummary(profile: MediaPendingProfile): string {
    const seasons = profile.seasons ?? [];
    if (seasons.length === 0 || !profile.enabled || !profile.matches) return '';
    const open = seasons.filter((season) => !season.satisfied).length;
    if (open === 0) return seasons.length === 1 ? 'The season has a video' : `All ${seasons.length} seasons have a video`;
    if (seasons.length === 1) return 'The season needs a video';
    return `${open} of ${seasons.length} seasons need${open === 1 ? 's' : ''} a video`;
  }

  /** A season row (Phase 10) has no `enabled`: its profile row says that. */
  protected stateOf(profile: Row): 'satisfied' | 'backoff' | 'pending' | 'disabled' | 'not-matching' {
    if (profile.satisfied) return 'satisfied';
    if (profile.backing_off) return 'backoff';
    if (profile.pending) return 'pending';
    if ('enabled' in profile && !profile.enabled) return 'disabled';
    return 'not-matching';
  }

  protected stateLabel(profile: Row): string {
    switch (this.stateOf(profile)) {
      case 'satisfied':
        return 'Satisfied';
      case 'backoff':
        return 'Backing off';
      case 'pending':
        return 'Pending';
      case 'disabled':
        return 'Disabled';
      case 'not-matching':
        return 'Not matching';
    }
  }

  protected stateDetail(profile: Row): string {
    switch (this.stateOf(profile)) {
      case 'satisfied': {
        let base: string;
        switch (profile.satisfied_via) {
          case 'own_download':
            base = 'Has its own download';
            break;
          case 'claim':
            base = 'Will claim an existing unassigned download';
            break;
          default:
            base = 'Satisfied by an existing download';
        }
        // With Upgrade To TMDB on, say what the upgrade makes of the
        // video, so nobody wonders why it was not replaced.
        switch (profile.upgrade_state) {
          case 'matched':
            return `${base}, and it is a TMDB video or a video you chose`;
          case 'awaiting_tmdb':
            return `${base}. ${this.awaitingDetail()}`;
          case 'unknown_kept':
            return `${base}. Trailarr does not know which video it is, so the TMDB upgrade keeps it; turn on Replace Unknown Videos in the profile to replace it`;
          default:
            return base;
        }
      }
      case 'backoff':
        return `${profile.attempt_count} failed attempt${profile.attempt_count === 1 ? '' : 's'}`;
      case 'pending':
        if (profile.upgrade) {
          // A TMDB video in another language is not one the profile can
          // use, so "not a TMDB video" was false next to the TMDB badge.
          const why =
            profile.upgrade_state === 'replace_unknown'
              ? 'Trailarr does not know which video it is'
              : 'it is not a TMDB video that this profile can use';
          return this.isMonitored()
            ? `Will replace the video with a TMDB video on the next run: ${why}`
            : `Would replace the video with a TMDB video (${why}), but this item is not monitored`;
        }
        if (profile.upgrade_state === 'awaiting_tmdb' && 'season' in profile) {
          // A season unit searches only with {season_number} in the query.
          return `Waits for TMDB to list a video of season ${profile.season}. Search YouTube is off for this profile, or its Search Query has no {season_number}. ${this.awaitingDetail(false)}`;
        }
        if (profile.upgrade_state === 'awaiting_tmdb') {
          // Search YouTube is off and no known video of the profile's type
          // suits it: nothing to try until TMDB lists one (Phase 9, W3).
          return `Waits for TMDB: no known video suits this profile, and Search YouTube is off for it. ${this.awaitingDetail(false)}`;
        }
        return this.isMonitored() ? 'Will download on the next run' : 'Would download, but this item is not monitored';
      case 'disabled':
        return 'Profile is disabled';
      case 'not-matching':
        return "Profile filters don't match this item";
    }
  }
}
