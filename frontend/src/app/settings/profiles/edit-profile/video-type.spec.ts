import {describe, expect, it} from 'vitest';
import {nonTrailerPlexNote, searchNote, seasonSearchNote} from './video-type';

describe('searchNote', () => {
  it('is empty for a trailer profile with the search on, the default', () => {
    expect(searchNote('trailer', true)).toBe('');
    expect(searchNote(undefined, undefined)).toBe('');
    expect(searchNote('', true)).toBe('');
  });

  it('says known videos only when the search is off, for any type', () => {
    expect(searchNote('trailer', false)).toContain('Search YouTube is off. Trailarr takes the Trailer');
    expect(searchNote('featurette', false)).toContain('takes the Featurette of a media item from its known videos only');
    expect(searchNote('featurette', false)).toContain('The search settings do not apply.');
  });

  it('warns when the search is on for a type other than Trailer', () => {
    const note = searchNote('behind_the_scenes', true);
    expect(note).toContain('Search YouTube is on for a Behind the Scenes profile.');
    expect(note).toContain('not checked against TMDB');
  });
});

describe('nonTrailerPlexNote', () => {
  it('is empty for a trailer profile', () => {
    expect(nonTrailerPlexNote('trailer')).toBe('');
    expect(nonTrailerPlexNote(null)).toBe('');
  });

  it('says the setting applies to trailer profiles only', () => {
    expect(nonTrailerPlexNote('teaser')).toBe(
      'Skip If Plex Has Trailer applies to trailer profiles only. A Teaser downloads even when Plex has a trailer.',
    );
  });

  it('says that a per-season profile has no Plex skip, for any type', () => {
    expect(nonTrailerPlexNote('trailer', true)).toContain('does not apply to a profile that downloads a video for each season');
  });
});

describe('seasonSearchNote', () => {
  it('is empty for a profile that is not per season', () => {
    expect(seasonSearchNote(false, true, '{title} trailer')).toBe('');
  });

  it('is empty when Search YouTube is off: each season then waits for TMDB by choice', () => {
    expect(seasonSearchNote(true, false, '{title} trailer')).toBe('');
  });

  it('is empty when the query has {season_number}', () => {
    expect(seasonSearchNote(true, true, '{title} season {season_number} trailer')).toBe('');
  });

  it('asks for {season_number} when a per-season profile searches without it', () => {
    expect(seasonSearchNote(true, true, '{title} trailer')).toContain('only when the Search Query has {season_number}');
  });
});
