import {parseTagIds} from './tag';
import {FileFolderInfo} from './filefolderinfo';
import {isTrailerType} from './trailerprofile';

/** The video id of a download when nothing shows which video it is: a file
 * Trailarr found on disk, or one saved before it recorded ids. Mirrors
 * UNKNOWN_YOUTUBE_ID in the backend. */
export const UNKNOWN_YOUTUBE_ID = 'unknown0000';

export function isUnknownVideo(youtubeId: string | null | undefined): boolean {
  return !youtubeId || youtubeId === UNKNOWN_YOUTUBE_ID;
}

export interface Download {
  id: number;
  path: string;
  file_name: string;
  file_hash: string;
  size: number;
  resolution: number; // e.g., 1080, 2160
  file_format: string; // e.g., "mp4", "mkv"
  video_format: string; // e.g., "h264", "h265"
  audio_format: string; // e.g., "aac", "ac3"
  audio_language: string | null; // e.g., "eng", "tel"
  subtitle_format: string | null; // e.g., "srt", "ass"
  subtitle_language: string | null; // e.g., "eng"
  duration: number; // in seconds
  youtube_id: string;
  youtube_channel: string;
  file_exists: boolean;
  profile_id: number; // ID of the TrailerProfile used
  /** True when the person said that this file, found on disk, is not a
   * trailer or extra. No profile claims it, and the no-profile warning
   * leaves it out. False when the backend does not send it. */
  ignored?: boolean;
  /** The kind of video: 'trailer', 'teaser', ... (Phase 9). 'trailer' when
   * the backend does not send it yet. */
  video_type: string;
  /** True when TMDB lists the video of this download for its media item
   * (#707). Feeds the TMDB badge. False when the backend does not send it. */
  tmdb_video: boolean;
  /** The season the video is for (Phase 10). Null for a movie and for a
   * video of the whole series. */
  season_number: number | null;
  media_id: number;
  added_at: Date; // When trailer was downloaded
  updated_at: Date; // When file was last modified
}

/** An active download with no profile that the person did not ignore:
 * the 'Unknown Profile' filter and the no-profile warning count it. */
export function isUnassignedDownload(download: Download): boolean {
  return download.file_exists && download.profile_id === 0 && !download.ignored;
}

export function parseDate(dateStr: string): Date | null {
  if (!dateStr) {
    return null; // Return epoch if dateStr is empty or invalid
  }
  if (dateStr.endsWith('Z')) {
    return new Date(dateStr);
  }
  return new Date(`${dateStr}Z`);
}

export function mapDownload(download: any): Download {
  return {
    ...download,
    file_exists: Boolean(download.file_exists),
    // SQLite sends the flag as 1 or 0.
    ignored: Boolean(download.ignored),
    video_type: download.video_type || 'trailer',
    // SQLite sends the flag as 1 or 0.
    tmdb_video: Boolean(download.tmdb_video),
    season_number: download.season_number ?? null,
    added_at: parseDate(download.added_at),
    updated_at: parseDate(download.updated_at),
  };
}

/** A media item with a trailer download currently in flight (runtime
 * state from the backend's in-memory registry — never stored in the DB). */
export interface InflightDownload {
  media_id: number;
  profile_id: number;
  /** True when the download waits for another download to finish (H27). */
  queued?: boolean;
}

/** True when a download for the media is queued or runs now. */
export function isDownloadInFlight(status: string): boolean {
  return status === 'downloading' || status === 'queued';
}

/** True for a download of the trailer type. A download with no type is a
 * trailer: the backend did not send the type, or the row is older than
 * Phase 9. The scan also records extras (featurettes, deleted scenes, ...)
 * as downloads, so a type check is needed wherever "has a trailer" is
 * meant. */
export function isTrailerDownload(download: Download): boolean {
  return isTrailerType(download.video_type);
}

/** True when the item has a trailer on disk: an active download of the
 * trailer type. An extra of another type does not count, so an item with
 * only a featurette is still 'missing' and stays off the Home page. The
 * `has_downloads` and `download_count` FILTERS keep counting every type. */
export function hasActiveTrailer(downloads: Download[]): boolean {
  return downloads.some((download) => download.file_exists && isTrailerDownload(download));
}

/** True when a trailer on disk is a video that TMDB lists for the item.
 * The library shows a TMDB badge for it (#707). */
export function hasTmdbTrailer(downloads: Download[]): boolean {
  return downloads.some((download) => download.file_exists && isTrailerDownload(download) && download.tmdb_video);
}

/** List-level status is computed from downloads + monitor (the backend
 * stores no status since v0.11.0). 'downloading' comes only from the
 * runtime in-flight overlay (MediaService.downloadingResource).
 * 'downloaded' needs a trailer: an extra alone leaves the item 'missing'. */
export function computeMediaStatus(monitor: boolean, downloads: Download[], downloading = false): string {
  if (downloading) return 'downloading';
  if (hasActiveTrailer(downloads)) return 'downloaded';
  if (monitor) return 'monitored';
  return 'missing';
}

export function buildDownloadMap(downloads: Download[]): Map<number, Download[]> {
  const downloadMap = new Map<number, Download[]>();

  // Group downloads by media_id
  downloads.forEach((download) => {
    if (!downloadMap.has(download.media_id)) {
      downloadMap.set(download.media_id, []);
    }
    downloadMap.get(download.media_id)!.push(download);
  });

  return downloadMap;
}

export interface Media {
  is_movie: boolean;
  connection_id: number;
  arr_id: number;
  title: string;
  clean_title: string;
  year: number;
  language: string;
  studio: string;
  media_exists: boolean;
  media_filename: string;
  season_count: number;
  overview: string;
  runtime: number;
  folder_path: string;
  imdb_id: string;
  txdb_id: string;
  tmdb_id: number | null;
  tvdb_id: number | null;
  title_slug: string;
  poster_url: string;
  fanart_url: string;
  poster_path: string;
  fanart_path: string;
  monitor: boolean;
  arr_monitored: boolean;
  status: string;
  id: number;
  added_at: Date;
  updated_at: Date;
  downloaded_at: Date;
  downloads: Download[];
  files: FileFolderInfo | null;
  /** How many videos Trailarr knows for this item (the `mediavideo` rows).
   * Not a column: the raw list endpoint computes it, and the `has_videos`
   * filter reads it. Phase 9 dropped `youtube_trailer_id` (H9). */
  video_count: number;
  /** The ids of the tags on this item (#491). Not a column: the raw list
   * endpoint reads them from `media_tag`, and the `tags` filter reads them. */
  tag_ids: number[];
  /** The names of those tags, by name. `MediaService.combinedMedia` fills
   * them from the tag list, so a renamed tag shows its new name. */
  tags: string[];

  plex_rating_key: string | null;
  plex_connection_id: number | null;
  plex_trailer: boolean | null;

  // Additional properties
  isImageLoaded: boolean;
}

export function mapMedia(media: any): Media {
  return {
    ...media,
    is_movie: Boolean(media.is_movie),
    media_exists: Boolean(media.media_exists),
    monitor: Boolean(media.monitor),
    arr_monitored: Boolean(media.arr_monitored),
    // Phase 5: the API no longer sends a status field — this is only a
    // first-paint value until the downloads map arrives and
    // computeMediaStatus takes over.
    status: media.monitor ? 'monitored' : 'missing',
    added_at: parseDate(media.added_at),
    updated_at: parseDate(media.updated_at),
    downloaded_at: parseDate(media.downloaded_at),
    video_count: Number(media.video_count ?? 0),
    tag_ids: parseTagIds(media.tag_ids),
    tags: [],
    isImageLoaded: false,
  };
}

export interface SearchMedia {
  id: number;
  title: string;
  year: number;
  imdb_id: string;
  txdb_id: string;
  tmdb_id: number | null;
  tvdb_id: number | null;
  is_movie: boolean;
  poster_path: string | null;
}

export interface FolderInfo {
  type: string;
  name: string;
  size: string;
  path: string;
  files: FolderInfo[];
  modified: Date;
  isExpanded: boolean;
}

export function mapFolderInfo(folder: any): FolderInfo {
  let _files = [
    {
      type: 'folder',
      name: 'None',
      size: '',
      path: '',
      files: [],
      modified: new Date(),
      isExpanded: false,
    },
  ];
  if (folder.files) {
    _files = folder.files.map((file: any) => (isFile(file) ? mapFileInfo(file) : mapFolderInfo(file)));
  }
  return {
    ...folder,
    isExpanded: false,
    modified: new Date(`${folder.created}`),
    files: _files,
  };
}

function mapFileInfo(file: any): FolderInfo {
  return {
    ...file,
    isExpanded: false,
    modified: new Date(`${file.created}`),
  };
}

function isFile(file: any): boolean {
  // Implement this function based on how you differentiate between a file and a folder in your data.
  // For example, you might check a 'type' property:
  return file.type === 'file';
}

/** Where Trailarr learned about a video. The order here is the order the
 * resolver tries them: your choice first, then the TMDB list, then the id
 * from Radarr or Sonarr, then a result of an earlier YouTube search. */
export type VideoSource = 'user' | 'tmdb' | 'arr' | 'search';

/** One video that Trailarr could download for a media item. */
export interface MediaVideo {
  id: number;
  media_id: number;
  video_id: string;
  source: VideoSource;
  season: number | null;
  video_type: string;
  sequence: number;
  language: string | null;
  name: string;
  official: boolean;
  published_at: string | null;
  added_at: string;
  updated_at: string;
}
