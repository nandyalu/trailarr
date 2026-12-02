export enum BooleanFilterCondition {
  // IS_TRUE = 'IS_TRUE',
  // IS_FALSE = 'IS_FALSE',
  EQUALS = 'EQUALS',
}

export enum DateFilterCondition {
  IS_AFTER = 'IS_AFTER',
  IS_BEFORE = 'IS_BEFORE',
  IN_THE_LAST = 'IN_THE_LAST',
  NOT_IN_THE_LAST = 'NOT_IN_THE_LAST',
  EQUALS = 'EQUALS',
  NOT_EQUALS = 'NOT_EQUALS',
}

export enum NumberFilterCondition {
  GREATER_THAN = 'GREATER_THAN',
  GREATER_THAN_EQUAL = 'GREATER_THAN_EQUAL',
  LESS_THAN = 'LESS_THAN',
  LESS_THAN_EQUAL = 'LESS_THAN_EQUAL',
  EQUALS = 'EQUALS',
  NOT_EQUALS = 'NOT_EQUALS',
}

export enum FileFilterCondition {
  CONTAINS = 'CONTAINS',
  NOT_CONTAINS = 'NOT_CONTAINS',
  EQUALS = 'EQUALS',
  NOT_EQUALS = 'NOT_EQUALS',
  STARTS_WITH = 'STARTS_WITH',
  NOT_STARTS_WITH = 'NOT_STARTS_WITH',
  ENDS_WITH = 'ENDS_WITH',
  NOT_ENDS_WITH = 'NOT_ENDS_WITH',
}

/** The conditions of the `tags` filter. The value is the id of a tag. */
export enum TagFilterCondition {
  CONTAINS = 'CONTAINS',
  NOT_CONTAINS = 'NOT_CONTAINS',
  IS_EMPTY = 'IS_EMPTY',
  IS_NOT_EMPTY = 'IS_NOT_EMPTY',
}

export enum StringFilterCondition {
  CONTAINS = 'CONTAINS',
  NOT_CONTAINS = 'NOT_CONTAINS',
  EQUALS = 'EQUALS',
  NOT_EQUALS = 'NOT_EQUALS',
  STARTS_WITH = 'STARTS_WITH',
  NOT_STARTS_WITH = 'NOT_STARTS_WITH',
  ENDS_WITH = 'ENDS_WITH',
  NOT_ENDS_WITH = 'NOT_ENDS_WITH',
  IS_EMPTY = 'IS_EMPTY',
  IS_NOT_EMPTY = 'IS_NOT_EMPTY',
}

// export enum FilterCondition {
//   // Boolean conditions
//   IS_TRUE = 'IS_TRUE',
//   IS_FALSE = 'IS_FALSE',

//   // String conditions
//   CONTAINS = 'CONTAINS',
//   NOT_CONTAINS = 'NOT_CONTAINS',
//   EQUAL = 'EQUAL',
//   NOT_EQUAL = 'NOT_EQUAL',
//   STARTS_WITH = 'STARTS_WITH',
//   NOT_START_WITH = 'NOT_START_WITH',
//   ENDS_WITH = 'ENDS_WITH',
//   NOT_END_WITH = 'NOT_END_WITH',
//   IS_EMPTY = 'IS_EMPTY',
//   IS_NOT_EMPTY = 'IS_NOT_EMPTY',

//   // Number conditions
//   GREATER = 'GREATER_THAN',
//   GREATER_THAN_EQUAL = 'GREATER_THAN_EQUAL',
//   LESS_THAN = 'LESS_THAN',
//   LESS_THAN_EQUAL = 'LESS_THAN_EQUAL',
//   // Also include 'EQUAL' and 'NOT_EQUAL' from string conditions.

//   // Date conditions
//   IS_AFTER = 'IS_AFTER',
//   IS_BEFORE = 'IS_BEFORE',
//   IN_THE_LAST = 'IN_THE_LAST',
//   NOT_IN_THE_LAST = 'NOT_IN_THE_LAST',
// }

export type FilterCondition =
  | BooleanFilterCondition
  | StringFilterCondition
  | NumberFilterCondition
  | DateFilterCondition
  | FileFilterCondition
  | TagFilterCondition;

// Virtual fields are computed from download/file rows instead of a media
// column. Every download field uses ANY semantics: the media matches when at
// least one of its downloads matches. These lists mirror the backend lists in
// backend/database/models/filter.py — update both together.
export const virtualBooleanFilterKeys = ['has_downloads', 'download_file_missing', 'has_unknown_profile_download', 'has_videos'];
export const virtualNumberFilterKeys = ['download_count', 'download_profile', 'download_resolution'];
export const virtualDateFilterKeys = ['download_added_at'];
// The type of a download: 'trailer', 'teaser', 'featurette', ... (Phase 9).
export const virtualStringFilterKeys = ['download_video_type'];

// View-only: profile (TRAILER) filters reject these — a profile filtering on
// its own downloads is circular. The backend enforces this too.
export const viewOnlyFilterKeys = [
  ...virtualBooleanFilterKeys,
  ...virtualNumberFilterKeys,
  ...virtualDateFilterKeys,
  ...virtualStringFilterKeys,
];

export const booleanFilterKeys = ['arr_monitored', 'is_movie', 'media_exists', 'monitor', ...virtualBooleanFilterKeys];

export const dateFilterKeys = ['added_at', 'downloaded_at', 'updated_at', ...virtualDateFilterKeys];

export const numberFilterKeys = [
  'arr_id',
  'connection_id',
  'id',
  'runtime',
  'season_count',
  'tmdb_id',
  'tvdb_id',
  'year',
  ...virtualNumberFilterKeys,
];
export const stringFilterKeys = [
  'clean_title',
  'folder_path',
  'imdb_id',
  'language',
  'media_filename',
  'overview',
  'studio',
  'title',
  'title_slug',
  'txdb_id',
  ...virtualStringFilterKeys,
];

export const fileFilterKeys = ['has_file', 'has_folder'];

// The tags of a media item (#491). The value is a tag id, so a view keeps
// working when the user renames the tag. Mirrors TAG_COLS in
// backend/database/models/filter.py.
export const tagFilterKeys = ['tags'];

// A profile (TRAILER) filter cannot use these YET. Unlike the view-only
// fields, tags are not circular: they are user input. Tags Stage 2 (with
// v0.15.0) lets a profile filter on them. Mirrors PROFILE_DEFERRED_COLS.
export const profileDeferredFilterKeys = [...tagFilterKeys];

export const allFilterKeys = [...booleanFilterKeys, ...dateFilterKeys, ...numberFilterKeys, ...stringFilterKeys, ...fileFilterKeys, ...tagFilterKeys].sort();

export interface Filter {
  id: number;
  filter_by: string;
  filter_condition: FilterCondition;
  filter_value: string;
  customfilter_id: number;
}

export interface FilterCreate {
  id: number | null;
  filter_by: string;
  filter_condition: FilterCondition;
  filter_value: string;
  customfilter_id: number | null;
}

export enum FilterType {
  HOME = 'HOME',
  MOVIES = 'MOVIES',
  SERIES = 'SERIES',
  TRAILER = 'TRAILER',
}

export interface CustomFilter {
  id: number;
  filter_type: FilterType;
  filter_name: string;

  filters: Filter[];
}

export interface CustomFilterCreate {
  id: number | null;
  filter_type: FilterType;
  filter_name: string;

  filters: FilterCreate[];
}
