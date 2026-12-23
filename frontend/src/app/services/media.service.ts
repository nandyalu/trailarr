import {HttpClient, HttpParams, httpResource} from '@angular/common/http';
import {computed, inject, Injectable, signal} from '@angular/core';
import {takeUntilDestroyed} from '@angular/core/rxjs-interop';
import {firstValueFrom, Observable} from 'rxjs';
import {environment} from '../../environment';
import {applySelectedFilter, applySelectedSort, MOVIES_ONLY_FILTERS} from '../media/utils/apply-filters';
import {buildMediaTreeMap, FileFolderInfo, mapFileFolderInfo} from '../models/filefolderinfo';
import {buildDownloadMap, computeMediaStatus, Download, FolderInfo, hasActiveTrailer, InflightDownload, isUnassignedDownload, mapDownload, mapFolderInfo, mapMedia, Media, MediaVideo, SearchMedia} from '../models/media';
import {FailingDownload, mapFailingDownloads, mapUnmonitoredUpgrades, UnmonitoredUpgrades} from '../models/pending';
import {mapMediaPending, MediaPendingView} from '../models/pending';
import {CustomfilterService} from './customfilter.service';
import {ProfileService} from './profile.service';
import {TagService} from './tag.service';
import {WebsocketService} from './websocket.service';

/** The localStorage key that remembers a closed unmonitored-upgrades banner. */
export const UNMONITORED_UPGRADES_DISMISSED_KEY = 'TrailarrUnmonitoredUpgradesDismissed';

/** Reads a 'true' flag from localStorage. Storage can be blocked, for
 * example in a private window: the flag is then off. */
function readStoredFlag(key: string): boolean {
  try {
    return localStorage.getItem(key) === 'true';
  } catch {
    return false;
  }
}

@Injectable({
  providedIn: 'root',
})
export class MediaService {
  private readonly httpClient = inject(HttpClient);
  private readonly customfilterService = inject(CustomfilterService);
  private readonly webSocketService = inject(WebsocketService);
  private readonly profileService = inject(ProfileService);
  private readonly tagService = inject(TagService);

  private mediaUrl = environment.apiUrl + environment.media;
  private filesUrl = environment.apiUrl + environment.files;

  // Signals from others
  readonly customFilters = this.customfilterService.viewFilters;

  // Constants
  readonly defaultDisplayCount = 50;

  // Signals
  readonly checkedMediaIDs = signal<number[]>([]);
  readonly displayCount = signal<number>(this.defaultDisplayCount);
  readonly inEditMode = signal<boolean>(false);
  readonly moviesOnly = signal<boolean | null>(null);
  readonly selectedMediaID = signal<number | null>(null);
  readonly selectedSort = signal<keyof Media>('added_at');
  readonly sortAscending = signal<boolean>(true);
  readonly selectedFilter = signal<string>('all');
  readonly selectedView = signal<'poster' | 'expanded' | 'table'>('poster');
  readonly expandedFields = signal<string[]>(['overview', 'runtime', 'language']);
  readonly tableColumns = signal<string[]>(['year', 'status', 'runtime', 'language', 'added_at']);

  // Resources
  readonly mediaResource = httpResource<Media[]>(() => ({url: this.mediaUrl + 'all_raw'}), {
    defaultValue: [],
    parse: (response) => {
      if (response && Array.isArray(response)) {
        return response.map(mapMedia);
      }
      return [];
    },
  });
  readonly mediaDownloadsResource = httpResource<Map<number, Download[]>>(() => ({url: this.mediaUrl + 'downloads_raw'}), {
    defaultValue: new Map<number, Download[]>(),
    parse: (response) => {
      if (response && Array.isArray(response)) {
        return buildDownloadMap(response.map(mapDownload));
      }
      return new Map<number, Download[]>();
    },
  });
  readonly mediaFilesResource = httpResource<Map<number, FileFolderInfo>>(() => ({url: this.filesUrl + 'files_raw'}), {
    defaultValue: new Map<number, FileFolderInfo>(),
    parse: (response) => {
      if (response && Array.isArray(response)) {
        return buildMediaTreeMap(response.map(mapFileFolderInfo));
      }
      return new Map<number, FileFolderInfo>();
    },
  });
  /** Per-profile download matrix for the selected media item — which
   * profiles match, which are satisfied by which download, which are
   * pending or backing off. Computed by the backend with the exact
   * satisfaction rule the download task uses. */
  readonly mediaPendingResource = httpResource<MediaPendingView | null>(
    () => {
      const mediaID = this.selectedMediaID();
      return mediaID === null ? undefined : {url: `${this.mediaUrl}${mediaID}/pending`};
    },
    {
      defaultValue: null,
      parse: (response) => (response ? mapMediaPending(response) : null),
    },
  );
  /** Runtime in-flight downloads (media_id -> queued). Backend pushes
   * reload="downloading" whenever it changes; empty on app restart by
   * construction, so a stuck 'downloading' status is impossible. A queued
   * download waits for another download to finish (H27). */
  readonly downloadingResource = httpResource<Map<number, boolean>>(() => ({url: this.mediaUrl + 'downloading'}), {
    defaultValue: new Map<number, boolean>(),
    parse: (response) => {
      const inflight = new Map<number, boolean>();
      if (response && Array.isArray(response)) {
        for (const item of response as InflightDownload[]) {
          inflight.set(item.media_id, item.queued ?? false);
        }
      }
      return inflight;
    },
  });

  // Computed Signals
  /** True once the downloads map has arrived at least once. Until then,
   * status falls back to the server-sent value instead of being computed
   * from an empty map (W5: no transient 'missing' flash on first paint).
   * During reloads httpResource retains the previous value, so computed
   * statuses never regress mid-refresh. */
  private readonly downloadsMapReady = computed(() => {
    const status = this.mediaDownloadsResource.status();
    return status === 'resolved' || status === 'reloading' || status === 'local';
  });

  /** Combined media list with associated files and downloads.
   * Phase 3: `status` is derived here — in-flight overlay first, then
   * downloads + monitor — never trusted from the stored column. */
  readonly combinedMedia = computed<Media[]>(() => {
    const mediaList = this.mediaResource.value();
    const downloadsMap = this.mediaDownloadsResource.value();
    const filesMap = this.mediaFilesResource.value();
    const downloadingMap = this.downloadingResource.value();
    const downloadsReady = this.downloadsMapReady();
    const tagNames = this.tagService.tagNames();
    return mediaList.map((media) => {
      const downloads = downloadsMap.get(media.id) || [];
      const files = filesMap.get(media.id) || null;
      let status = media.status;
      if (downloadingMap.has(media.id)) {
        status = downloadingMap.get(media.id) ? 'queued' : 'downloading';
      } else if (downloadsReady) {
        status = computeMediaStatus(media.monitor, downloads);
      }
      return {
        ...media,
        files: files,
        downloads: downloads,
        status: status,
        // A tag that the list does not know yet (just created) is left out
        // until the tag list reloads.
        tags: media.tag_ids
          .map((id) => tagNames.get(id))
          .filter((name): name is string => name !== undefined)
          .sort((a, b) => a.localeCompare(b)),
      };
    });
  });

  /** Filtered and sorted media list based on the current filters and sort options
   *
   * @reacts  to changes in:
   * - combinedMedia
   * - moviesOnly
   * - selectedFilter
   * - selectedSort
   * - sortAscending
   *
   * @use  this is the main media list to display in the UI
   */
  readonly filteredSortedMedia = computed(() => {
    // Apply the moviesOnly filter
    let _moviesOnly = this.moviesOnly();
    let moviesOnlyMediaList: Media[];
    switch (_moviesOnly) {
      case true: {
        moviesOnlyMediaList = this.combinedMedia().filter((media) => media.is_movie);
        break;
      }
      case false: {
        moviesOnlyMediaList = this.combinedMedia().filter((media) => !media.is_movie);
        break;
      }
      case null: {
        // The Home page lists the media that has a trailer: an active
        // download of the trailer type. An extra (a featurette, a deleted
        // scene) that the scan recorded does not count (Phase 9). The
        // failing filter is the exception: a failed download has no
        // trailer, and that is the point of showing it (Copilot review on
        // #696).
        moviesOnlyMediaList =
          this.selectedFilter() === 'failing_downloads'
            ? this.combinedMedia()
            : this.combinedMedia().filter((media) => hasActiveTrailer(media.downloads));
        break;
      }
    }
    // Filter the media list by the selected filter option
    let mediaList = applySelectedFilter(moviesOnlyMediaList, this.selectedFilter(), this.customFilters(), this.failingMediaIds());
    // Sort the media list by the selected sort option
    // Sorts the list in place. If sortAscending is false, reverses the list
    applySelectedSort(mediaList, this.selectedSort(), this.sortAscending());
    return mediaList;
  });

  /** Media list to display based on the current display count */
  readonly displayMedia = computed(() => this.filteredSortedMedia().slice(0, this.displayCount()));

  /** How many media items the current view matched — the numerator of the
   * header count. Counts the whole filtered list, not the paged slice. */
  readonly filteredCount = computed(() => this.filteredSortedMedia().length);

  /** How many media items the current page and filter could show at most,
   * before trailer state narrows the list — the denominator of the header
   * count.
   *
   * The Home page lists only media that already has a trailer, so dividing by
   * the whole library is what makes its count read as coverage. Home's
   * 'movies' and 'series' options narrow by type as well, so the denominator
   * follows them — otherwise a movies count would be shown over a whole-library
   * total. */
  readonly scopedMediaCount = computed(() => {
    const isMovie = this.moviesOnly() ?? MOVIES_ONLY_FILTERS[this.selectedFilter()] ?? null;
    if (isMovie === null) {
      return this.combinedMedia().length;
    }
    return this.combinedMedia().filter((media) => media.is_movie === isMovie).length;
  });

  /** Count of media items that have an active download with no profile
   * assigned (profile_id=0) — drives the 'Unknown Profile' quick filter
   * and the review banner. Counts a download of any type: an unattributed
   * extra is still something to assign to a profile. An ignored download
   * does not count: the person said it is not a trailer or extra. */
  readonly unknownProfileCount = computed(() => {
    return this.combinedMedia().filter((media) => media.downloads.some((d) => isUnassignedDownload(d))).length;
  });

  /** The downloads that keep failing (GET /media/failing) — drives the
   * 'Failing Downloads' quick filter and its review banner. The backend
   * reads only the attempt rows, which exist while a download fails, so
   * this is small. Reloads with the downloads. */
  readonly failingDownloadsResource = httpResource<FailingDownload[]>(() => ({url: this.mediaUrl + 'failing'}), {
    defaultValue: [],
    parse: (response) => (Array.isArray(response) ? mapFailingDownloads(response) : []),
  });
  readonly failingMediaIds = computed(() => new Set(this.failingDownloadsResource.value().map((item) => item.media_id)));
  readonly failingCount = computed(() => this.failingMediaIds().size);

  /** The user closed the banner about unmonitored items that the TMDB
   * upgrade skips. Kept in this browser only. */
  readonly unmonitoredUpgradesDismissed = signal<boolean>(readStoredFlag(UNMONITORED_UPGRADES_DISMISSED_KEY));

  /** The unmonitored items with a trailer that Upgrade To TMDB Trailer
   * skips (GET /media/unmonitored_upgrades, #707). Not read once the user
   * closed the banner. The list depends on the profiles, so it is read
   * again when a profile changes. */
  readonly unmonitoredUpgradesResource = httpResource<UnmonitoredUpgrades>(
    () => {
      if (this.unmonitoredUpgradesDismissed()) return undefined;
      const profiles = this.profileService.allProfiles;
      // Wait for the profiles, so that the first load is one request.
      if (profiles.isLoading()) return undefined;
      profiles.value();
      return {url: this.mediaUrl + 'unmonitored_upgrades'};
    },
    {
      defaultValue: {media_ids: [], other_downloads: 0},
      parse: (response) => mapUnmonitoredUpgrades(response),
    },
  );

  /** Closes the banner about unmonitored items for good, in this browser. */
  dismissUnmonitoredUpgrades(): void {
    this.unmonitoredUpgradesDismissed.set(true);
    try {
      localStorage.setItem(UNMONITORED_UPGRADES_DISMISSED_KEY, 'true');
    } catch {}
  }

  /** Currently selected media item based on the selectedMediaID */
  readonly selectedMedia = computed(() => {
    const mediaID = this.selectedMediaID();
    if (mediaID === null) {
      return null;
    }
    return this.combinedMedia().find((media) => media.id === mediaID) || null;
  });

  /** Media item that comes before the currently selected media item in the filtered and sorted media list */
  readonly previousMedia = computed(() => {
    const mediaID = this.selectedMediaID();
    if (mediaID === null) {
      return null;
    }
    const mediaList = this.filteredSortedMedia();
    const currentIndex = mediaList.findIndex((media) => media.id === mediaID);
    if (currentIndex > 0) {
      return mediaList[currentIndex - 1];
    }
    return null;
  });

  /** Media item that comes after the currently selected media item in the filtered and sorted media list */
  readonly nextMedia = computed(() => {
    const mediaID = this.selectedMediaID();
    if (mediaID === null) {
      return null;
    }
    const mediaList = this.filteredSortedMedia();
    const currentIndex = mediaList.findIndex((media) => media.id === mediaID);
    if (currentIndex < mediaList.length - 1) {
      return mediaList[currentIndex + 1];
    }
    return null;
  });

  constructor() {
    // Load global view field configs from localStorage once on startup
    const savedExpandedFields = localStorage.getItem('TrailarrExpandedFields');
    if (savedExpandedFields) {
      try {
        const parsed: unknown = JSON.parse(savedExpandedFields);
        if (Array.isArray(parsed) && parsed.every((v) => typeof v === 'string')) {
          this.expandedFields.set(parsed);
        }
      } catch {}
    }
    const savedTableColumns = localStorage.getItem('TrailarrTableColumns');
    if (savedTableColumns) {
      try {
        const parsed: unknown = JSON.parse(savedTableColumns);
        if (Array.isArray(parsed) && parsed.every((v) => typeof v === 'string')) {
          this.tableColumns.set(parsed);
        }
      } catch {}
    }

    // Subscribe to WebSocket updates to reload media data when necessary
    this.webSocketService.toastMessage.pipe(takeUntilDestroyed()).subscribe((msg) => {
      if (msg.reload?.includes('media')) {
        this.mediaResource.reload();
        // A monitor change can add items to the banner or remove them.
        this.unmonitoredUpgradesResource.reload();
      }
      if (msg.reload?.includes('files')) {
        this.mediaFilesResource.reload();
      }
      if (msg.reload?.includes('downloads')) {
        this.mediaDownloadsResource.reload();
        // A download that succeeded clears its attempt row, so the failing
        // list changes with the downloads.
        this.failingDownloadsResource.reload();
      }
      if (msg.reload?.includes('downloading')) {
        this.downloadingResource.reload();
      }
      // The profile matrix depends on downloads and attempt state — refresh
      // it whenever either may have changed (no-op unless a media details
      // page is open).
      if (msg.reload?.includes('downloads') || msg.reload?.includes('downloading')) {
        if (this.selectedMediaID() !== null) {
          this.mediaPendingResource.reload();
        }
      }
    });
  }

  /**
   * Refreshes all media-related content by reloading the media, media files, and media downloads resources.
   *
   * @returns {void} This method does not return a value.
   */
  refreshContent(): void {
    this.mediaResource.reload();
    this.mediaFilesResource.reload();
    this.mediaDownloadsResource.reload();
    this.downloadingResource.reload();
    this.unmonitoredUpgradesResource.reload();
  }

  /**
   * Handles the event when a media item is selected, either by checking or unchecking a checkbox.
   * Adds or removes the media item from the selectedMedia array based on the checkbox state.
   *
   * @param {Media} media - The media item that was selected.
   * @param {boolean} checked - Indicates whether the media item was checked or unchecked.
   * @returns {void}
   */
  onMediaChecked(media: Media, checked: boolean): void {
    if (checked) {
      this.checkedMediaIDs.update((ids) => [...ids, media.id]);
    } else {
      this.checkedMediaIDs.update((ids) => ids.filter((id) => id !== media.id));
    }
  }

  /**
   * Searches for media items that match the given search term.
   *
   * @param searchTerm - The term to search for within the media titles.
   * @returns An array of media items whose titles include the search term.
   */
  searchMedia(searchTerm: string): Observable<SearchMedia[]> {
    let url = `${this.mediaUrl}search`;
    let params = new HttpParams().set('query', searchTerm);
    return this.httpClient.get<SearchMedia[]>(url, {params: params});
  }

  searchLocal(query: string, limit = 25): Media[] {
    const bracketPattern = /\[([^\]]*)\]/g;
    const filters: string[] = [];
    let match;
    while ((match = bracketPattern.exec(query)) !== null) {
      const f = match[1].trim();
      if (f) filters.push(f);
    }
    const baseQuery = query
      .replace(/\[([^\]]*)\]/g, '')
      .trim()
      .toLowerCase();

    return this.combinedMedia()
      .filter((m) => {
        if (baseQuery) {
          if (!m.title.toLowerCase().includes(baseQuery) && !m.clean_title.toLowerCase().includes(baseQuery)) return false;
        }
        for (const f of filters) {
          if (/^id=\d+$/i.test(f)) {
            // id=<number> → exact id match
            if (m.id !== parseInt(f.slice(3), 10)) return false;
          } else if (/^\d{4}$/.test(f)) {
            // Exactly 4 digits → year (exact)
            if (m.year !== parseInt(f, 10)) return false;
          } else {
            // Everything else → language, imdb_id, tmdb_id, tvdb_id, txdb_id, studio
            const fl = f.toLowerCase();
            if (
              !m.language.toLowerCase().includes(fl) &&
              !(m.imdb_id ?? '').toLowerCase().includes(fl) &&
              !String(m.tmdb_id ?? '').includes(fl) &&
              !String(m.tvdb_id ?? '').includes(fl) &&
              !(m.txdb_id ?? '').toLowerCase().includes(fl) &&
              !(m.studio ?? '').toLowerCase().includes(fl)
            )
              return false;
          }
        }
        return true;
      })
      .slice(0, limit);
  }

  /**
   * Updates the status of multiple media items in a batch operation.
   *
   * @param mediaIDs - An array of media item IDs to update.
   * @param action - The action to perform on the media items. \
   * Possible values are:
   * - `monitor`: Monitor the specified media items.
   * - `unmonitor`: Unmonitor the specified media items.
   * - `delete`: Delete the trailers for specified media items.
   * - `download`: Download the trailers specified media items.
   * @param profileID - The ID of the profile to use for the batch update. \
   * If not provided, defaults to -1. \
   * Only required for `download` action.
   * @returns An Observable that emits the response from the server.
   */
  batchUpdate(mediaIDs: number[], action: string, profileID: number = -1, tagID: number | null = null): Observable<any> {
    const url = `${this.mediaUrl}batch_update`;
    return this.httpClient.post(url, {
      media_ids: mediaIDs,
      action: action.toLowerCase(),
      profile_id: profileID,
      // The tag for the `tag` and `untag` actions (#491).
      tag_id: tagID,
    });
  }

  /**
   * Downloads a trailer for a Media item.
   *
   * @param mediaID - The ID of the Media item to download the trailer for.
   * @param profileID - The ID of the profile to use for downloading the trailer.
   * @param ytID - The YouTube ID of the trailer to download. Can be an empty string.
   * @param season - The season, for a per-season profile. Null for any other profile.
   * @returns - An Observable that emits the response from the server.
   * - If an error occurs during the request, the Observable will emit an error.
   */
  downloadMediaTrailer(mediaID: number, profileID: number, ytID: string, season: number | null = null): Observable<any> {
    let params = new HttpParams().set('profile_id', profileID).set('yt_id', ytID);
    if (season !== null) params = params.set('season', season);
    const url = `${this.mediaUrl}${mediaID}/download`;
    return this.httpClient.post(url, {}, {params: params});
  }

  /**
   * Toggles the monitoring status of a Media item.
   *
   * @param mediaID - The ID of the Media item to toggle the monitoring status for.
   * @param monitor - If `true`, the Media item will be monitored. \
   * If `false`, the Media item will not be monitored.
   * @returns An Observable that emits the response from the server.
   * If an error occurs during the request, the Observable will emit an error.
   */
  monitorMedia(mediaID: number, monitor: boolean): Observable<any> {
    const params = new HttpParams().set('monitor', monitor);
    const url = `${this.mediaUrl}${mediaID}/monitor`;
    return this.httpClient.post(url, {}, {params: params});
  }

  /**
   * Assigns a trailer profile to a download of a Media item.
   * Used to manually attribute downloads recorded without a profile.
   *
   * @param mediaID - The ID of the Media item the download belongs to.
   * @param downloadID - The ID of the download to update.
   * @param profileID - The ID of the trailer profile to assign.
   * @returns An Observable that emits the response from the server.
   * If an error occurs during the request, the Observable will emit an error.
   */
  /**
   * Ignores a download that has no profile, or stops ignoring it.
   *
   * @param mediaID - The ID of the Media item of the download.
   * @param downloadID - The ID of the download.
   * @param ignored - True to ignore the download, false to stop.
   */
  setDownloadIgnored(mediaID: number, downloadID: number, ignored: boolean): Observable<any> {
    const params = new HttpParams().set('ignored', ignored);
    const url = `${this.mediaUrl}${mediaID}/downloads/${downloadID}/ignore`;
    return this.httpClient.put(url, {}, {params: params});
  }

  updateDownloadProfile(mediaID: number, downloadID: number, profileID: number): Observable<any> {
    const params = new HttpParams().set('profile_id', profileID);
    const url = `${this.mediaUrl}${mediaID}/downloads/${downloadID}/profile`;
    return this.httpClient.put(url, {}, {params: params});
  }

  /**
   * Deletes the trailer for a Media item.
   *
   * @param mediaID - The ID of the Media item to delete the trailer for.
   * @returns An Observable that emits the response from the server.
   * If an error occurs during the request, the Observable will emit an error.
   */
  deleteMediaTrailer(mediaID: number): Observable<any> {
    const url = `${this.mediaUrl}${mediaID}/trailer`;
    return this.httpClient.delete(url);
  }

  async fetchMediaFiles(mediaID: number): Promise<FolderInfo> {
    const url = `${this.mediaUrl}${mediaID}/files`;
    const files = await firstValueFrom(this.httpClient.get<FolderInfo>(url));
    return mapFolderInfo(files);
  }

  rescanMediaFiles(mediaID: number): Observable<any> {
    const url = `${this.mediaUrl}${mediaID}/rescan_files`;
    return this.httpClient.post(url, {});
  }

  /**
   * Searches for a media trailer by its ID.
   *
   * @param {number} mediaID - The ID of the media to search for.
   * @param {number} profileID - The ID of the profile to use for the search.
   * @param {number | null} season - The season, for a per-season profile.
   * @returns {Observable<any>} An observable containing the search results.
   */
  searchMediaTrailer(mediaID: number, profileID: number, season: number | null = null): Observable<any> {
    let params = new HttpParams().set('profile_id', profileID);
    if (season !== null) params = params.set('season', season);
    const url = `${this.mediaUrl}${mediaID}/search`;
    return this.httpClient.post(url, {}, {params: params});
  }

  /**
   * Gets every video Trailarr knows for a media item, best first.
   *
   * @param {number} mediaID - The ID of the media item.
   * @returns {Observable<MediaVideo[]>} The known videos, in the order a
   * download would use them.
   */
  getMediaVideos(mediaID: number): Observable<MediaVideo[]> {
    return this.httpClient.get<MediaVideo[]>(`${this.mediaUrl}${mediaID}/videos`);
  }

  /**
   * Adds a video that the user chose. Trailarr tries it before every other
   * source, and no task removes it.
   *
   * @param {number} mediaID - The ID of the media item.
   * @param {string} ytID - A YouTube ID, or a YouTube link to read it from.
   * @param {string} language - The language the video is in, as a 2-letter
   * code. A profile asking for that language can then use it. Empty suits a
   * profile that takes any language.
   * @param {string} videoType - What the video is: 'trailer', 'teaser',
   * 'featurette', ... (Phase 9). A profile of that type can then use it.
   * @returns {Observable<MediaVideo>} The video that was added.
   */
  addMediaVideo(mediaID: number, ytID: string, language: string = '', videoType: string = 'trailer'): Observable<MediaVideo> {
    let params = new HttpParams().set('yt_id', ytID);
    if (language) {
      params = params.set('language', language);
    }
    if (videoType && videoType !== 'trailer') {
      params = params.set('video_type', videoType);
    }
    return this.httpClient.post<MediaVideo>(`${this.mediaUrl}${mediaID}/videos`, {}, {params: params});
  }

  /**
   * Removes one known video from a media item.
   *
   * @param {number} mediaID - The ID of the media item.
   * @param {string} videoID - The YouTube ID to remove.
   * @param {number | null} season - The season of the video; null for the
   *   video of the movie or of the whole show.
   * @returns {Observable<any>} The response from the server.
   */
  deleteMediaVideo(mediaID: number, videoID: string, season: number | null = null): Observable<any> {
    let params = new HttpParams().set('video_id', videoID);
    if (season != null) {
      params = params.set('season', season);
    }
    return this.httpClient.delete(`${this.mediaUrl}${mediaID}/videos`, {params});
  }
}
