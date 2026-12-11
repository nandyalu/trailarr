/**
 * The order of the profile list for a manual search or download (#707).
 *
 * The dialog selected the first profile of the whole list, so a TV show
 * got Movie Trailers. The profiles whose filters match the item now come
 * first, and the others say that they do not match.
 */
import {TrailerProfileRead} from 'src/app/models/trailerprofile';
import {noSeasonToPick, orderProfiles, seasonChoices} from './profile-select-dialog.component';

function profile(id: number, name: string): TrailerProfileRead {
  return {id, customfilter: {id, filter_name: name, filters: []}} as unknown as TrailerProfileRead;
}

const MOVIES = profile(1, 'Movie Trailers');
const SERIES = profile(2, 'TV Trailers');
const FOURK = profile(3, '4K Trailers');

describe('orderProfiles', () => {
  it('puts the matching profiles first, in the order given, and marks the others', () => {
    const options = orderProfiles([MOVIES, SERIES, FOURK], [3, 2]);

    expect(options.map((o) => [o.profile.id, o.matches])).toEqual([
      [3, true],
      [2, true],
      [1, false],
    ]);
  });

  it('keeps the list and marks nothing while the matching profiles are not known', () => {
    const options = orderProfiles([MOVIES, SERIES], null);

    expect(options.map((o) => [o.profile.id, o.matches])).toEqual([
      [1, true],
      [2, true],
    ]);
  });

  it('marks every profile when none matches, and skips an id it does not know', () => {
    const options = orderProfiles([MOVIES, SERIES], [99]);

    expect(options.map((o) => [o.profile.id, o.matches])).toEqual([
      [1, false],
      [2, false],
    ]);
  });
});

describe('seasonChoices (Phase 10)', () => {
  it('offers seasons 1 to the season count for a per-season profile', () => {
    expect(seasonChoices({...SERIES, per_season: true}, 3)).toEqual([1, 2, 3]);
  });

  it('offers no season for a profile that downloads one video for the show', () => {
    expect(seasonChoices(SERIES, 3)).toEqual([]);
  });

  it('offers no season for a movie or a show with no seasons, and none for no profile', () => {
    expect(seasonChoices({...SERIES, per_season: true}, 0)).toEqual([]);
    expect(seasonChoices(undefined, 3)).toEqual([]);
  });
});

describe('noSeasonToPick (#787 review)', () => {
  const perSeason = {...SERIES, per_season: true} as TrailerProfileRead;

  it('is true for a per-season profile and a series with no seasons', () => {
    expect(noSeasonToPick(perSeason, 0)).toBe(true);
  });

  it('is false when the series has seasons, or the profile takes none', () => {
    expect(noSeasonToPick(perSeason, 3)).toBe(false);
    expect(noSeasonToPick(SERIES, 0)).toBe(false);
    expect(noSeasonToPick(undefined, 0)).toBe(false);
  });
});
