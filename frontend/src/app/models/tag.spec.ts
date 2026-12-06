/**
 * Tags on media items (#491, plans/track-tags.md Stage 1).
 *
 * A view stores the id of a tag, so it keeps working when the user renames
 * the tag, and it matches nothing when the user deletes the tag (W1).
 */
import {getFilterConditions, getFilterFieldGroups, getFilterValueType} from '../media/dialogs/edit-filter-dialog/form-schema';
import {applyTagFilter} from '../media/utils/apply-filters';
import {TagFilterCondition} from './customfilter';
import {mapMedia} from './media';
import {normalizeTagName, parseTagIds, tagNameKey} from './tag';

describe('parseTagIds', () => {
  it('reads the ids that the raw list sends', () => {
    expect(parseTagIds('3,7')).toEqual([3, 7]);
    expect(parseTagIds('12')).toEqual([12]);
  });

  it('reads no tags as an empty list', () => {
    expect(parseTagIds(null)).toEqual([]);
    expect(parseTagIds(undefined)).toEqual([]);
    expect(parseTagIds('')).toEqual([]);
  });

  it('gives every media item its tag ids', () => {
    expect(mapMedia({id: 1, tag_ids: '4,2'}).tag_ids).toEqual([4, 2]);
    expect(mapMedia({id: 1}).tag_ids).toEqual([]);
  });
});

describe('normalizeTagName', () => {
  it('trims the name and collapses its spaces, as the backend does (W5)', () => {
    expect(normalizeTagName('  Reviewed   twice ')).toBe('Reviewed twice');
    expect(normalizeTagName('   ')).toBe('');
  });
});

describe('tagNameKey', () => {
  it('makes names one tag across case, also for non-ASCII letters', () => {
    expect(tagNameKey(' Été ')).toBe(tagNameKey('été'));
    expect(tagNameKey('REVIEWED')).toBe('reviewed');
  });
});

describe('applyTagFilter', () => {
  it('matches an item that has the tag', () => {
    expect(applyTagFilter([3, 7], TagFilterCondition.CONTAINS, '7')).toBe(true);
    expect(applyTagFilter([3], TagFilterCondition.CONTAINS, '7')).toBe(false);
  });

  it('matches an item that does not have the tag', () => {
    expect(applyTagFilter([3], TagFilterCondition.NOT_CONTAINS, '7')).toBe(true);
    expect(applyTagFilter([7], TagFilterCondition.NOT_CONTAINS, '7')).toBe(false);
  });

  it('matches an item with no tags, or with any tag', () => {
    expect(applyTagFilter([], TagFilterCondition.IS_EMPTY, '')).toBe(true);
    expect(applyTagFilter([1], TagFilterCondition.IS_EMPTY, '')).toBe(false);
    expect(applyTagFilter([1], TagFilterCondition.IS_NOT_EMPTY, '')).toBe(true);
  });

  it('matches nothing for a tag that was deleted (W1)', () => {
    // A deleted tag is on no item, so CONTAINS finds no item.
    expect(applyTagFilter([3, 7], TagFilterCondition.CONTAINS, '99')).toBe(false);
  });
});

describe('the tags field in the filter editor', () => {
  const mediaKeys = (type: 'HOME' | 'TRAILER') => getFilterFieldGroups(type).find((g) => g.label === 'Media')!.keys;

  it('is in the Media group of a view', () => {
    expect(mediaKeys('HOME')).toContain('tags');
  });

  it('is offered to a profile too (Tags Stage 2)', () => {
    expect(mediaKeys('TRAILER')).toContain('tags');
  });

  it('does not offer is_movie to a profile: the profile has a kind (Phase 10)', () => {
    expect(mediaKeys('TRAILER')).not.toContain('is_movie');
    expect(mediaKeys('HOME')).toContain('is_movie');
  });

  it('offers the four tag conditions and a tag picker', () => {
    expect(getFilterConditions('tags')).toEqual(['CONTAINS', 'NOT_CONTAINS', 'IS_EMPTY', 'IS_NOT_EMPTY']);
    expect(getFilterValueType('tags', 'CONTAINS')).toBe('tag');
    expect(getFilterValueType('tags', 'IS_EMPTY')).toBe('none');
  });
});
