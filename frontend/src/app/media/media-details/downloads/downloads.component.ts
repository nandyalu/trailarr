import {DatePipe} from '@angular/common';
import {ChangeDetectionStrategy, Component, computed, inject, input} from '@angular/core';
import {RouterLink} from '@angular/router';
import {DurationSecondsConvertPipe} from 'src/app/shared/pipes/duration-seconds-pipe';
import {FileSizePipe} from 'src/app/shared/pipes/file-size.pipe';
import {Download} from 'src/app/models/media';
import {videoTypeLabel} from 'src/app/models/trailerprofile';
import {MediaService} from 'src/app/services/media.service';
import {ProfileService} from 'src/app/services/profile.service';
import {WebsocketService} from 'src/app/services/websocket.service';

@Component({
  selector: 'media-downloads',
  imports: [DatePipe, DurationSecondsConvertPipe, FileSizePipe, RouterLink],
  templateUrl: './downloads.component.html',
  styleUrl: './downloads.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DownloadsComponent {
  private readonly profileService = inject(ProfileService);
  private readonly mediaService = inject(MediaService);
  private readonly webSocketService = inject(WebsocketService);

  downloads = input.required<Download[]>();
  hasDownloads = computed(() => this.downloads().length > 0);

  /** The downloads in season order, so the video of each season of a series
   * reads in sequence. The sort is stable, so other downloads keep their order. */
  sortedDownloads = computed(() => [...this.downloads()].sort((a, b) => (a.season_number ?? -1) - (b.season_number ?? -1)));

  allProfiles = computed(() => this.profileService.allProfiles.value());

  /** True for a movie, false for a series. Null shows every profile. */
  isMovie = input<boolean | null>(null);

  /** The profiles that can own a download: of the kind of the media item,
   * per-season for a season video, and not per-season for a whole-show
   * video. The server refuses the others (Phase 10). */
  assignableProfiles(download: Download) {
    const isMovie = this.isMovie();
    const isSeasonVideo = download.season_number != null;
    return this.allProfiles().filter(
      (profile) => (isMovie == null || (profile.for_movies !== false) === isMovie) && !!profile.per_season === isSeasonVideo,
    );
  }

  // Map of profile IDs to profile names, used for displaying download profile names in template
  profilesMap = computed(() => {
    const profiles = this.profileService.allProfiles.value();
    const _profileMap = new Map<number, string>();
    profiles.forEach((profile) => {
      _profileMap.set(profile.id, profile.customfilter.filter_name);
    });
    return _profileMap;
  });

  /** The type of a download as a person reads it: 'Trailer', 'Featurette',
   * ... A download saved before Phase 9 has no type and reads as a trailer. */
  typeLabel(download: Download): string {
    return videoTypeLabel(download.video_type || 'trailer');
  }

  getYouTubeUrl(youtubeId: string): string {
    return `https://www.youtube.com/watch?v=${youtubeId}`;
  }

  /**
   * Opens the assign dropdown above the button when there isn't enough room
   * below it in the viewport. Applied on click (before the popover opens)
   * because CSS position-try-fallbacks doesn't fire for in-flow anchors.
   */
  setDropdownDirection(button: HTMLElement, popover: HTMLElement, download: Download) {
    // One row per profile, plus the divider and the Ignore row.
    const estimatedHeight = 24 + (Math.max(1, this.assignableProfiles(download).length) + 1) * 40 + 9;
    const spaceBelow = window.innerHeight - button.getBoundingClientRect().bottom;
    popover.classList.toggle('open-up', spaceBelow < estimatedHeight);
  }

  /**
   * Assigns a trailer profile to a download that has no profile linked
   * (profile_id=0). Success toast arrives via the websocket broadcast;
   * downloads are reloaded so the new profile shows up.
   */
  assignProfile(download: Download, profileId: number, popover: HTMLElement) {
    popover.hidePopover();
    this.mediaService.updateDownloadProfile(download.media_id, download.id, profileId).subscribe({
      next: () => {
        this.mediaService.mediaDownloadsResource.reload();
      },
      error: (error) => {
        this.webSocketService.showToast(error.error?.detail || 'Failed to assign profile!', 'Error');
      },
    });
  }

  /**
   * Ignores a download that has no profile (a file that is not a trailer or
   * extra for Trailarr), or stops ignoring it. The file stays on disk. Success
   * toast arrives via the websocket broadcast; downloads are reloaded.
   */
  setIgnored(download: Download, ignored: boolean, popover: HTMLElement) {
    popover.hidePopover();
    this.mediaService.setDownloadIgnored(download.media_id, download.id, ignored).subscribe({
      next: () => {
        this.mediaService.mediaDownloadsResource.reload();
      },
      error: (error) => {
        this.webSocketService.showToast(error.error?.detail || 'Failed to change the download!', 'Error');
      },
    });
  }
}
