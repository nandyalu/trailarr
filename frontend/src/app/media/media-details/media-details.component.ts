import {TitleCasePipe} from '@angular/common';
import {ChangeDetectionStrategy, Component, computed, effect, inject, Injector, input, signal, ViewContainerRef} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {Router, RouterLink} from '@angular/router';
import {catchError, of} from 'rxjs';
import {CopyToClipboardDirective} from 'src/app/shared/directives/copy-to-clipboard.directive';
import {RemoveStartingSlashPipe} from 'src/app/shared/pipes/remove-starting-slash.pipe';
import {ConnectionService} from 'src/app/services/connection.service';
import {LoadIndicatorComponent} from 'src/app/shared/load-indicator';
import {isDownloadInFlight, MediaVideo} from 'src/app/models/media';
import {DEFAULT_VIDEO_TYPE, TrailerProfileRead, VIDEO_TYPE_OPTIONS, VIDEO_TYPES, videoTypeLabel} from 'src/app/models/trailerprofile';
import {ProfileService} from 'src/app/services/profile.service';
import {RouteMedia} from 'src/routing';
import {DurationConvertPipe} from '../../shared/pipes/duration-pipe';
import {MediaService} from '../../services/media.service';
import {WebsocketService} from '../../services/websocket.service';
import {orderProfiles, ProfileOption, ProfileSelectDialogComponent} from '../dialogs/profile-select-dialog/profile-select-dialog.component';
import {DownloadsComponent} from './downloads/downloads.component';
import {FilesComponent} from './files/files.component';
import {MediaEventsComponent} from './media-events/media-events.component';
import {PendingComponent} from './pending/pending.component';
import {MediaTagsComponent} from './tags/media-tags.component';

/** The known videos of one type, in the order the server sent them. */
export interface VideoGroup {
  type: string;
  label: string;
  videos: MediaVideo[];
}

/** The stored type of a video, read defensively: an empty or unknown value
 * is a trailer, as the backend's `normalize_video_type` reads it. */
export function normalizeVideoType(value: string | null | undefined): string {
  const normalized = (value ?? '').trim().toLowerCase();
  return VIDEO_TYPES.includes(normalized) ? normalized : DEFAULT_VIDEO_TYPE;
}

/** Groups videos by type: Trailer first, then the other types in the order
 * of the enum. Inside a group the server order stays — it is the order the
 * resolver tries them. TMDB lists featurettes before trailers for some
 * titles, so an ungrouped list hid the trailer. */
export function groupVideosByType(videos: MediaVideo[]): VideoGroup[] {
  const groups = new Map<string, MediaVideo[]>();
  for (const video of videos) {
    const type = normalizeVideoType(video.video_type);
    if (!groups.has(type)) {
      groups.set(type, []);
    }
    groups.get(type)!.push(video);
  }
  return VIDEO_TYPES.filter((type) => groups.has(type)).map((type) => ({
    type,
    label: videoTypeLabel(type),
    videos: groups.get(type)!,
  }));
}

@Component({
  selector: 'app-media-details',
  imports: [
    CopyToClipboardDirective,
    DownloadsComponent,
    DurationConvertPipe,
    FilesComponent,
    FormsModule,
    MediaTagsComponent,
    LoadIndicatorComponent,
    MediaEventsComponent,
    PendingComponent,
    RemoveStartingSlashPipe,
    RouterLink,
    TitleCasePipe,
  ],
  templateUrl: './media-details.component.html',
  styleUrl: './media-details.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    '(document:keydown)': 'handleKeyboardEvent($event)',
  },
})
export class MediaDetailsComponent {
  private readonly mediaService = inject(MediaService);
  private readonly connectionService = inject(ConnectionService);
  private readonly profileService = inject(ProfileService);
  private readonly webSocketService = inject(WebsocketService);
  private readonly viewContainerRef = inject(ViewContainerRef);
  private readonly injector = inject(Injector);
  private readonly router = inject(Router);

  RouteMedia = RouteMedia;

  mediaId = input(0, {transform: Number});
  selectedMedia = this.mediaService.selectedMedia;
  previousMedia = this.mediaService.previousMedia;
  nextMedia = this.mediaService.nextMedia;
  isLoading = computed(() => this.mediaService.mediaResource.isLoading());
  isLoadingMonitor = signal<boolean>(false);
  isLoadingDownload = signal<boolean>(false);
  protected readonly isInFlight = isDownloadInFlight;
  arr_url = computed(() => {
    let media = this.selectedMedia();
    if (!media) return '';
    let connections = this.connectionService.connectionsResource.value();
    let connection = connections.find((c) => c.id == media.connection_id);
    if (!connection) return '';
    let baseUrl = connection.external_url && connection.external_url.length > 0 ? connection.external_url : connection.url;
    if (baseUrl.endsWith('/')) {
      baseUrl = baseUrl.slice(0, -1);
    }
    const arrType = connection.arr_type.toLowerCase();
    if (arrType == 'radarr') {
      return baseUrl + '/movie/' + media.txdb_id;
    } else if (arrType == 'sonarr') {
      return baseUrl + '/series/' + media.title_slug;
    }
    return '';
  });

  plex_url = computed(() => {
    const media = this.selectedMedia();
    if (!media?.plex_rating_key || !media?.plex_connection_id) return '';
    const connections = this.connectionService.connectionsResource.value();
    const connection = connections.find((c) => c.id === media.plex_connection_id);
    if (!connection?.machine_identifier) return '';
    const baseUrl = (connection.external_url?.length > 0 ? connection.external_url : connection.url).replace(/\/$/, '');
    return `${baseUrl}/web/index.html#!/server/${connection.machine_identifier}/details?key=%2Flibrary%2Fmetadata%2F${media.plex_rating_key}`;
  });

  // Load media data when the media ID changes
  mediaIDChangeEffect = effect(() => {
    const mediaId = this.mediaId();
    this.mediaService.selectedMediaID.set(mediaId);
    // Read the known videos here rather than with the media data: the
    // media object changes on every websocket update, and during a
    // download that is often. Reading them there sent a request each time.
    this.loadKnownVideos();
  });

  /** Every video Trailarr knows for this item, in the order it would use
   * them. The first one is what a trailer download takes right now. */
  readonly knownVideos = signal<MediaVideo[]>([]);

  /** The known videos by type, Trailer first. */
  readonly videoGroups = computed(() => groupVideosByType(this.knownVideos()));

  /** The video the Watch button opens: the first known trailer, in
   * resolver order, which is what a trailer download takes. The list
   * holds every type, and a user row or a TMDB featurette can come before
   * the first trailer, so the first row of the whole list is not it. When
   * the item has no trailer, the first video of any type. Phase 9 dropped
   * the stored YouTube id, so the list is the only record. */
  readonly firstVideo = computed<MediaVideo | null>(() => {
    const videos = this.knownVideos();
    return videos.find((video) => normalizeVideoType(video.video_type) === DEFAULT_VIDEO_TYPE) ?? videos[0] ?? null;
  });

  /** The tooltip of the Watch button: says which video it opens. */
  readonly watchTitle = computed(() => {
    const video = this.firstVideo();
    if (!video) return 'Trailarr knows no video for this item';
    if (normalizeVideoType(video.video_type) === DEFAULT_VIDEO_TYPE) return 'Opens the first known trailer on YouTube';
    return `Trailarr knows no trailer for this item. Opens the first known ${videoTypeLabel(video.video_type).toLowerCase()} on YouTube`;
  });

  /** The 7 types a video can be, for the add form. */
  readonly videoTypeOptions = VIDEO_TYPE_OPTIONS;

  /** What the user typed into the add form: a YouTube id or URL. */
  newVideoUrl = '';

  /** The language of the video being added, as a 2-letter code. Empty
   * means the video suits a profile that takes any language. */
  videoLanguage = '';

  /** The type of the video being added. */
  newVideoType: string = DEFAULT_VIDEO_TYPE;

  /** Set when the user typed a video that TMDB lists for this item.
   * Trailarr keeps the TMDB row, so the TMDB badge of its download stays.
   * The note goes away when the user changes the link or the item. */
  readonly tmdbListedNotice = signal<string | null>(null);

  private readonly clearTmdbNoticeEffect = effect(() => {
    this.mediaId();
    this.tmdbListedNotice.set(null);
  });

  mediaDataChangeEffect = effect(() => {
    const media = this.selectedMedia();
    if (media) {
      this.isLoadingDownload.set(isDownloadInFlight(media.status));
    }
  });

  handleKeyboardEvent(event: KeyboardEvent) {
    // Check if the active element is an input, textarea, or contenteditable element
    const activeElement = document.activeElement as HTMLElement;
    const isInputField =
      activeElement.tagName === 'INPUT' ||
      activeElement.tagName === 'TEXTAREA' ||
      activeElement.tagName === 'SELECT' ||
      activeElement.isContentEditable;
    // Skip if Ctrl, Alt, or Meta key is pressed
    if (event.ctrlKey || event.altKey || event.metaKey) {
      return;
    }
    // Check if the event is a keydown event and the media ID is set
    if (!isInputField && event.type === 'keydown' && this.mediaId()) {
      // Check if the 'ArrowRight' key is pressed
      if (event.key === 'ArrowRight' || event.key.toLowerCase() === 'n') {
        // If the 'ArrowRight' key is pressed, open Next Media
        let nextMedia1 = this.nextMedia();
        if (nextMedia1) {
          // If there is no next media, navigate to the first media in the list
          this.router.navigate([RouteMedia, nextMedia1.id]);
        }
      }
      // Check if the 'ArrowLeft' key is pressed
      else if (event.key === 'ArrowLeft' || event.key.toLowerCase() === 'p') {
        // If the 'ArrowLeft' key is pressed, open Previous Media
        let previousMedia1 = this.previousMedia();
        if (previousMedia1) {
          // If there is no previous media, navigate to the last media in the list
          this.router.navigate([RouteMedia, previousMedia1.id]);
        }
      }
    }
  }

  /** The ids of the profiles whose filters match this item, in priority
   * order. Null until the profile matrix has loaded. */
  readonly matchingProfileIds = computed<number[] | null>(() => {
    const view = this.mediaService.mediaPendingResource.value();
    if (!view || view.media_id !== this.mediaId()) return null;
    return view.profiles.filter((row) => row.matches).map((row) => row.profile_id);
  });

  openProfileSelectDialog(isNextActionSearch: boolean): void {
    // Open the dialog for selecting a profile
    const dialogRef = this.viewContainerRef.createComponent(ProfileSelectDialogComponent);
    // The profiles that match this item come first (#707). The profile
    // matrix can still be loading, so the dialog follows it while open.
    const syncMatching = effect(() => dialogRef.setInput('matchingProfileIds', this.matchingProfileIds()), {injector: this.injector});
    dialogRef.onDestroy(() => syncMatching.destroy());
    // Download sends the id of a typed video, and the backend records it
    // as the type of the profile. Offer only the profiles of its type.
    // A movie takes a movie profile, a series a series profile (Phase 10).
    const profiles =
      !isNextActionSearch && this.newVideoUrl.trim()
        ? this.profilesForType(this.newVideoType).map((option) => option.profile)
        : this.profileService.allProfiles.value().filter((profile) => this.isOfItsKind(profile));
    dialogRef.setInput('profiles', profiles);
    // A per-season profile asks for a season of the series (Phase 10).
    const media = this.selectedMedia();
    if (media && !media.is_movie) {
      dialogRef.setInput('seasonCount', media.season_count ?? 0);
    }
    dialogRef.instance.onSubmit.subscribe((profileId: number) => {
      this.onProfileChosen(profileId, isNextActionSearch, dialogRef.instance.selectedSeason());
      setTimeout(() => {
        dialogRef.destroy(); // Destroy the dialog component after use
      }, 3000);
    });
    dialogRef.instance.onClosed.subscribe(() => {
      // Handle dialog close
      setTimeout(() => {
        dialogRef.destroy(); // Destroy the dialog when closed
      }, 3000);
    });
  }

  /**
   * Does what the Search or the Download button asked for, with the
   * profile chosen in the dialog.
   *
   * A video in the add form that is not added yet is the one the user
   * means to download. Download adds it first, then downloads it (#707).
   *
   * @param {number} profileId - The ID of the chosen profile.
   * @param {boolean} isNextActionSearch - True for the Search button.
   * @param {number | null} season - The season for a per-season profile, else null.
   */
  onProfileChosen(profileId: number, isNextActionSearch: boolean, season: number | null = null): void {
    if (isNextActionSearch) {
      this.searchTrailer(profileId, season);
    } else if (this.newVideoUrl.trim()) {
      // The item of the added video, not the one open when the add
      // finishes: the user can move to the next item meanwhile.
      this.addChosenVideo((video) => this.downloadTrailer(profileId, video.video_id, video.media_id, season));
    } else {
      this.downloadTrailer(profileId, '', this.mediaId(), season);
    }
  }

  /**
   * Downloads a video for the current media with a profile.
   *
   * Without a video id the backend picks the video: the first known video
   * of the profile's type, or a YouTube search for a trailer profile. With
   * one, it downloads that video.
   *
   * @param {number} profileId - The ID of the profile to use.
   * @param {string} videoId - The YouTube id to download, or empty.
   * @param {number} mediaId - The media item. Defaults to the open one.
   * @param {number | null} season - The season for a per-season profile, else null.
   */
  downloadTrailer(profileId: number, videoId: string = '', mediaId: number = this.mediaId(), season: number | null = null): void {
    this.isLoadingDownload.set(true);
    this.mediaService
      .downloadMediaTrailer(mediaId, profileId, videoId, season)
      .pipe(
        catchError((error) => {
          this.webSocketService.showToast(error.error?.detail || 'Could not start the download.', 'Error');
          this.isLoadingDownload.set(false);
          return of('');
        }),
      )
      .subscribe((res: string) => {
        if (res) {
          console.log(res);
        }
      });
  }

  /** The profiles that download the given type of video. A profile with no
   * stored type is a trailer profile. The profiles that match this item
   * come first, and the others say that they do not match.
   * With a season given (a known video), only the profiles that take it:
   * a season video goes to a per-season profile, a show video to any other
   * profile (Phase 10). */
  profilesForType(videoType: string | null | undefined, season?: number | null): ProfileOption[] {
    const wanted = normalizeVideoType(videoType);
    const profiles: TrailerProfileRead[] = this.profileService.allProfiles
      .value()
      .filter((profile) => normalizeVideoType(profile.video_type) === wanted)
      .filter((profile) => this.isOfItsKind(profile))
      .filter((profile) => season === undefined || !!profile.per_season === (season !== null));
    return orderProfiles(profiles, this.matchingProfileIds());
  }

  /** True when the profile is of the kind of the open item: a movie
   * profile for a movie, a series profile for a series (Phase 10). The
   * backend refuses the other kind. */
  isOfItsKind(profile: TrailerProfileRead): boolean {
    const media = this.selectedMedia();
    return !media || (profile.for_movies !== false) === media.is_movie;
  }

  /** Downloads one known video with the chosen profile. */
  downloadKnownVideo(video: MediaVideo, profileId: number, popover: HTMLElement) {
    popover.hidePopover();
    this.webSocketService.showToast(`Downloading ${video.name || video.video_id}...`);
    this.downloadTrailer(profileId, video.video_id, this.mediaId(), video.season);
  }

  /**
   * Toggles the monitoring status of the current media item.
   *
   * This method sets the `isLoadingMonitor` flag to true, then toggles the `monitor` status of the media item.
   * It calls the `monitorMedia` method of `mediaService` with the media ID and the new monitor status.
   * Once the subscription receives a response, it logs the response, updates the media's monitor status,
   * and sets the `isLoadingMonitor` flag to false.
   */
  monitorMedia() {
    // console.log('Toggling Media Monitoring');
    this.isLoadingMonitor.set(true);
    const monitor = !this.selectedMedia()?.monitor;
    this.mediaService
      .monitorMedia(this.mediaId(), monitor)
      .pipe(
        catchError((error) => {
          this.webSocketService.showToast(error.error?.detail || 'Could not change the monitor status.', 'Error');
          this.isLoadingMonitor.set(false);
          return of(null);
        }),
      )
      .subscribe((res: string | null) => {
        if (res === null) return;
        console.log(res);
        this.selectedMedia()!.monitor = monitor;
        this.isLoadingMonitor.set(false);
        // The profile matrix says whether the download task skips the item.
        this.mediaService.mediaPendingResource.reload();
      });
  }

  searchTrailer(profileID: number, season: number | null = null) {
    // console.log('Searching for trailer');
    this.webSocketService.showToast('Searching for trailer...');
    this.isLoadingDownload.set(true);
    this.mediaService
      .searchMediaTrailer(this.mediaId(), profileID, season)
      .pipe(
        catchError((error) => {
          console.error('Error searching trailer:', error.error.detail);
          this.webSocketService.showToast(error.error.detail, 'Error');
          this.isLoadingDownload.set(false);
          return of('');
        }),
      )
      .subscribe(() => {
        this.isLoadingDownload.set(false);
        this.loadKnownVideos();
      });
  }

  /** Adds the video in the add form as one the user chose, with its
   * language and type.
   *
   * @param then - Runs with the added video, when the add worked.
   */
  addChosenVideo(then?: (video: MediaVideo) => void) {
    const url = this.newVideoUrl.trim();
    if (!url) {
      return;
    }
    this.tmdbListedNotice.set(null);
    this.webSocketService.showToast('Saving your video...');
    this.isLoadingDownload.set(true);
    this.mediaService
      .addMediaVideo(this.mediaId(), url, this.videoLanguage.trim(), this.newVideoType)
      .pipe(
        catchError((error) => {
          this.isLoadingDownload.set(false);
          if (error.status === 409) {
            // TMDB lists this video for the item. It is in Known videos
            // already, so the note points there and nothing downloads.
            this.tmdbListedNotice.set(error.error?.detail || 'TMDB lists this video for this item already.');
          } else {
            this.webSocketService.showToast(error.error?.detail || 'Could not add the video.', 'Error');
          }
          return of(null);
        }),
      )
      .subscribe((row) => {
        this.isLoadingDownload.set(false);
        if (row) {
          this.newVideoUrl = '';
          this.videoLanguage = '';
          this.newVideoType = DEFAULT_VIDEO_TYPE;
          this.loadKnownVideos();
          then?.(row);
        }
      });
  }

  /** Reads the known videos for the media item that is open. */
  loadKnownVideos() {
    const mediaId = this.mediaId();
    if (!mediaId) {
      return;
    }
    this.mediaService
      .getMediaVideos(mediaId)
      .pipe(
        catchError(() => {
          // The list is extra information, so a failure to read it must
          // not take over the page.
          return of([] as MediaVideo[]);
        }),
      )
      .subscribe((videos) => this.knownVideos.set(videos));
  }

  /** Removes one known video. A video you chose comes back only if you add
   * it again; a video from TMDB comes back with the next refresh. */
  removeKnownVideo(videoId: string, season: number | null = null) {
    this.mediaService
      .deleteMediaVideo(this.mediaId(), videoId, season)
      .pipe(
        catchError((error) => {
          this.webSocketService.showToast(error.error?.detail || 'Could not remove the video.', 'Error');
          return of(null);
        }),
      )
      .subscribe((result) => {
        if (result !== null) {
          this.webSocketService.showToast('Trailarr removed the video.');
          this.loadKnownVideos();
        }
      });
  }

  /** How a source reads on the page. */
  sourceLabel(source: MediaVideo['source']): string {
    switch (source) {
      case 'user':
        return 'You chose this';
      case 'tmdb':
        return 'TMDB';
      case 'arr':
        return 'Radarr / Sonarr';
      case 'search':
        return 'YouTube search';
      default:
        return source;
    }
  }

  /** How a type reads on the page. */
  typeLabel(videoType: string | null | undefined): string {
    return videoTypeLabel(normalizeVideoType(videoType));
  }

  youtubeLink(videoId: string): string {
    return `https://www.youtube.com/watch?v=${videoId}`;
  }

  /**
   * Opens a new browser tab to play the first known video: the one a
   * download would take. Does nothing when Trailarr knows no video.
   *
   * @returns {void}
   */
  openTrailer(): void {
    const video = this.firstVideo();
    if (!video) {
      return;
    }
    window.open(this.youtubeLink(video.video_id), '_blank');
  }
}
