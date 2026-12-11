import {ChangeDetectionStrategy, Component, computed, ElementRef, inject, input, linkedSignal, output, viewChild} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {TrailerProfileRead} from 'src/app/models/trailerprofile';
import {ProfileService} from 'src/app/services/profile.service';

/** One option of the profile list, with the reason it comes last. */
export interface ProfileOption {
  profile: TrailerProfileRead;
  matches: boolean;
}

/**
 * Puts the profiles whose filters match the media item first, in the order
 * given, and the others after them, in their own order (#707).
 *
 * @param profiles - Every profile, in the order the profile list gives.
 * @param matchingIds - The ids of the profiles that match, best first.
 * Null when the caller does not know which profiles match: the list then
 * keeps its order, and no profile is marked.
 */
export function orderProfiles(profiles: readonly TrailerProfileRead[], matchingIds: readonly number[] | null): ProfileOption[] {
  if (matchingIds === null) {
    return profiles.map((profile) => ({profile, matches: true}));
  }
  const byId = new Map(profiles.map((profile) => [profile.id, profile]));
  const matching = matchingIds.map((id) => byId.get(id)).filter((profile): profile is TrailerProfileRead => profile !== undefined);
  const matchingSet = new Set(matching.map((profile) => profile.id));
  return [
    ...matching.map((profile) => ({profile, matches: true})),
    ...profiles.filter((profile) => !matchingSet.has(profile.id)).map((profile) => ({profile, matches: false})),
  ];
}

/**
 * The seasons a manual search or download can pick for a profile (Phase 10).
 * A per-season profile downloads one video for each season, from season 1 to
 * the season count. Any other profile takes no season: the list is empty.
 */
export function seasonChoices(profile: TrailerProfileRead | undefined, seasonCount: number): number[] {
  if (!profile?.per_season || seasonCount < 1) {
    return [];
  }
  return Array.from({length: seasonCount}, (_, i) => i + 1);
}

/**
 * True when a per-season profile has no season to pick: the series has no
 * seasons yet. The server refuses such a request, so the dialog says why and
 * keeps Confirm off (#787 review).
 */
export function noSeasonToPick(profile: TrailerProfileRead | undefined, seasonCount: number): boolean {
  return !!profile?.per_season && seasonChoices(profile, seasonCount).length === 0;
}

@Component({
  selector: 'app-profile-select-dialog',
  imports: [FormsModule],
  templateUrl: './profile-select-dialog.component.html',
  styleUrl: './profile-select-dialog.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ProfileSelectDialogComponent {
  protected readonly profileService = inject(ProfileService);
  protected readonly allProfiles = this.profileService.allProfiles.value;

  /** The ids of the profiles whose filters match the media item, best
   * first. They come first, and the first is selected. Null keeps the
   * list as it is. */
  readonly matchingProfileIds = input<readonly number[] | null>(null);

  /** The profiles to offer. Null offers every profile. A video that the
   * user typed is downloaded only with a profile of its type. */
  readonly profiles = input<readonly TrailerProfileRead[] | null>(null);

  /** The season count of the series. A per-season profile then asks for
   * a season. 0 for a movie. */
  readonly seasonCount = input<number>(0);

  onSubmit = output<number>();
  onClosed = output<void>();

  protected readonly options = computed(() => orderProfiles(this.profiles() ?? this.allProfiles(), this.matchingProfileIds()));

  /** The first option, until the user picks another one. */
  readonly selectedProfileID = linkedSignal(() => this.options()[0]?.profile.id ?? 0);

  /** The seasons the selected profile can take. Empty for a profile that
   * downloads one video for the whole item. */
  protected readonly seasons = computed(() =>
    seasonChoices(
      this.options().find((option) => option.profile.id === this.selectedProfileID())?.profile,
      this.seasonCount(),
    ),
  );

  /** True when the selected profile wants a season and the series has
   * none yet. The server would refuse the request, so Confirm is off. */
  protected readonly noSeasonToPick = computed(() =>
    noSeasonToPick(
      this.options().find((option) => option.profile.id === this.selectedProfileID())?.profile,
      this.seasonCount(),
    ),
  );

  /** The season to search or download for, or null when the profile takes
   * none. Season 1 until the user picks another one. The caller reads it. */
  readonly selectedSeason = linkedSignal<number[], number | null>({
    source: this.seasons,
    computation: (seasons) => seasons[0] ?? null,
  });

  readonly profileSelectDialog = viewChild.required<ElementRef<HTMLDialogElement>>('profileSelectDialog');
  protected showDialog = () => this.profileSelectDialog().nativeElement.showModal();
  protected closeDialog = () => this.profileSelectDialog().nativeElement.close();

  ngAfterViewInit() {
    this.showDialog();
  }

  onConfirm() {
    this.onSubmit.emit(this.selectedProfileID());
    this.closeDialog();
  }

  onCancel() {
    this.onClosed.emit();
    this.closeDialog();
  }
}
