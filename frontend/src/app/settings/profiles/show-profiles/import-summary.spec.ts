/** The toast after a profile import says what the import did (Phase 10). */
import {ProfileImportResult} from 'src/app/models/trailerprofile';
import {profileFileName} from '../edit-profile/edit-profile.component';
import {importSummary} from './show-profiles.component';

function result(partial: Partial<ProfileImportResult>): ProfileImportResult {
  return {
    profile: {customfilter: {filter_name: 'Anime Series'}} as ProfileImportResult['profile'],
    created_tags: [],
    ignored_fields: [],
    app_version: '0.15.0',
    ...partial,
  };
}

describe('importSummary', () => {
  it('names the profile', () => {
    expect(importSummary(result({}))).toBe("Trailarr imported the profile 'Anime Series'.");
  });

  it('names the tags it created and the settings it left out', () => {
    const text = importSummary(result({created_tags: ['Anime', 'Kids'], ignored_fields: ['new_setting']}));

    expect(text).toContain('It created the tags: Anime, Kids.');
    expect(text).toContain('left them out: new_setting.');
  });
});

describe('profileFileName', () => {
  it('makes a safe file name from the profile name', () => {
    expect(profileFileName('Movie Trailers (4K)!')).toBe('movie-trailers-4k');
    expect(profileFileName('***')).toBe('profile');
  });
});
