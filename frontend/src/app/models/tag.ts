/** A tag that the user puts on media items (#491). */
export interface Tag {
  id: number;
  name: string;
  /** How many media items have the tag. */
  media_count: number;
  added_at: string;
}

/** The longest name a tag can have. The backend refuses a longer one. */
export const TAG_NAME_MAX_LENGTH = 50;

/**
 * Trims a tag name and changes each run of spaces to one space, as the
 * backend does. Two names that differ only in spaces are one tag.
 */
export function normalizeTagName(name: string): string {
  return name.split(/\s+/).filter(Boolean).join(' ');
}

/**
 * The key that makes two tag names one tag: the name in lower case. It is
 * the rule of the backend (`tag_name_key`): JavaScript `toLowerCase()` and
 * Python `str.lower()` use the same Unicode case mapping, so 'Été' and
 * 'été' are one tag in both.
 */
export function tagNameKey(name: string): string {
  return normalizeTagName(name).toLowerCase();
}

/**
 * Reads the `tag_ids` column of `/media/all_raw`: '3,7', or null when the
 * item has no tags.
 */
export function parseTagIds(raw: unknown): number[] {
  if (raw === null || raw === undefined || raw === '') return [];
  return String(raw)
    .split(',')
    .map((id) => Number(id))
    .filter((id) => Number.isInteger(id) && id > 0);
}
