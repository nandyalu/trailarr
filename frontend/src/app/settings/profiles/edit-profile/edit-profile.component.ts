import {ChangeDetectionStrategy, Component, computed, effect, ElementRef, inject, input, signal, viewChild} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {Router} from '@angular/router';
import {EditFilterDialogComponent} from 'src/app/media/dialogs/edit-filter-dialog/edit-filter-dialog.component';
import {ArrType} from 'src/app/models/connection';
import {CustomFilter} from 'src/app/models/customfilter';
import {isTrailerType, TrailerProfileCreate, VIDEO_TYPE_LABELS, VIDEO_TYPES} from 'src/app/models/trailerprofile';
import {ConnectionService} from 'src/app/services/connection.service';
import {MediaService} from 'src/app/services/media.service';
import {ProfileService} from 'src/app/services/profile.service';
import {SettingsService} from 'src/app/services/settings.service';
import {WebsocketService} from 'src/app/services/websocket.service';
import {HelpLinkIconComponent} from 'src/app/shared/help-link-icon/help-link-icon.component';
import {LoadIndicatorComponent} from 'src/app/shared/load-indicator';
import {OptionsSettingComponent} from '../settings/options-setting/options-setting.component';
import {RangeSettingComponent} from '../settings/range-setting/range-setting.component';
import {TextSettingComponent} from '../settings/text-setting/text-setting.component';
import {countUnknownVideos, unknownVideosNote} from './unknown-videos';
import {nonTrailerPlexNote, searchNote, seasonSearchNote} from './video-type';

@Component({
  selector: 'app-edit-profile',
  imports: [
    EditFilterDialogComponent,
    FormsModule,
    HelpLinkIconComponent,
    LoadIndicatorComponent,
    OptionsSettingComponent,
    RangeSettingComponent,
    TextSettingComponent,
  ],
  templateUrl: './edit-profile.component.html',
  styleUrl: './edit-profile.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EditProfileComponent {
  protected profileService = inject(ProfileService);
  private readonly connectionService = inject(ConnectionService);
  private readonly settingsService = inject(SettingsService);
  private readonly mediaService = inject(MediaService);
  private readonly router = inject(Router);
  private readonly websocketService = inject(WebsocketService);

  profileId = input(0, {
    transform: (value: any) => {
      const num = Number(value);
      return isNaN(num) ? 0 : num;
    },
  });
  protected readonly profile = this.profileService.selectedProfile;
  protected readonly newProfileName = signal<string>('');
  protected readonly profileJSON = signal<string>('{}');
  /** `protected` `readonly` Signal to toggle the Add/Edit Filter Dialog */
  protected readonly editFilterDialogOpen = signal(false);

  protected readonly minLimitMax = computed(() => {
    let _profile = this.profile();
    if (_profile && _profile.max_duration) {
      return _profile.max_duration - 60;
    }
    return 540; // Default to 600 - 60 seconds (9 minutes)
  });
  protected readonly maxLimitMin = computed(() => {
    let _profile = this.profile();
    if (_profile && _profile.min_duration) {
      return _profile.min_duration + 60;
    }
    return 90; // Default to 30 + 60 seconds (1.5 minutes)
  });

  videoTypeOptions = VIDEO_TYPES;
  videoTypeLabels = VIDEO_TYPE_LABELS;

  /** True when the profile downloads a trailer. A profile without a type
   * is a trailer profile. Skip If Plex Has Trailer shows for it alone. */
  readonly isTrailerProfile = computed(() => isTrailerType(this.profile()?.video_type));
  /** True when the profile searches YouTube when no known video suits it.
   * The search settings show only then. A missing value means on. */
  readonly searchOn = computed(() => this.profile()?.search_youtube !== false);
  /** The banner at the top of the Search section: where the videos come
   * from, given the type and the Search YouTube setting. */
  readonly searchNote = computed(() => searchNote(this.profile()?.video_type, this.profile()?.search_youtube));
  /** True for a series profile that downloads a video for each season. */
  readonly perSeason = computed(() => !!this.profile()?.per_season);
  /** True for a movie profile. A profile with no value is for movies. */
  readonly forMovies = computed(() => this.profile()?.for_movies !== false);
  /** Skip If Plex Has Trailer shows for a trailer profile that downloads
   * one video for the movie or the show (Phase 10, R5). */
  readonly showPlexSkip = computed(() => this.isTrailerProfile() && !this.perSeason());
  /** The note in place of Skip If Plex Has Trailer when it does not show. */
  readonly nonTrailerPlexNote = computed(() => nonTrailerPlexNote(this.profile()?.video_type, this.perSeason()));
  /** The note about `{season_number}` in the Search section. */
  readonly seasonSearchNote = computed(() =>
    seasonSearchNote(this.perSeason(), this.profile()?.search_youtube, this.profile()?.search_query),
  );

  kindOptions = ['true', 'false'];
  kindLabels: Record<string, string> = {true: 'Movies', false: 'Series'};

  trueFalseOptions = ['true', 'false'];
  fileFormatOptions = ['mkv', 'mp4', 'webm'];
  audioFormatOptions = ['aac', 'ac3', 'eac3', 'flac', 'opus', 'copy'];
  videoFormatOptions = ['h264', 'h265', 'vp8', 'vp9', 'av1', 'copy'];
  videoResolutionOptions = ['480', '720', '1080', '1440', '2160', '0']; // '0' for best
  subtitleFormatOptions = ['srt', 'vtt'];
  plexResolutionOptions = ['480', '720', '1080', '1440', '2160'];

  protected readonly hasPlex = computed(() => this.connectionService.connectionsResource.value().some((c) => c.arr_type === ArrType.Plex));

  /** Only TMDB records which language a trailer is in, so the trailer
   * language can do nothing until a TMDB API key is set. The field is
   * disabled until then, and says why. */
  readonly hasTmdbKey = computed(() => !!this.settingsService.settings()?.tmdb_api_key);

  /** Upgrade To TMDB needs a TMDB list, which needs a key, and it
   * takes from the list, which Always Search never does. Either way it
   * could do nothing, so it cannot be turned on, and it says why. */
  readonly upgradeBlockedReason = computed(() => {
    if (!this.hasTmdbKey()) return 'Add a TMDB API key in Settings > General to use this.';
    if (this.profile()?.always_search) return 'Turn off Always Search to use this. Always Search never takes a TMDB video.';
    return '';
  });

  /** How many trailers of this profile have an unknown video, next to
   * Replace Unknown Videos, so the impact is known before the setting is
   * turned on. Reads the downloads the library already loads. */
  readonly unknownVideosNote = computed(() =>
    unknownVideosNote(countUnknownVideos(this.mediaService.mediaDownloadsResource.value().values(), this.profile()?.id)),
  );

  helpLinks = {
    general: 'https://nandyalu.github.io/trailarr/user-guide/settings/profiles/settings/general/',
    file: 'https://nandyalu.github.io/trailarr/user-guide/settings/profiles/settings/file/',
    audio: 'https://nandyalu.github.io/trailarr/user-guide/settings/profiles/settings/audio/',
    video: 'https://nandyalu.github.io/trailarr/user-guide/settings/profiles/settings/video/',
    subtitle: 'https://nandyalu.github.io/trailarr/user-guide/settings/profiles/settings/subtitle/',
    search: 'https://nandyalu.github.io/trailarr/user-guide/settings/profiles/settings/search/',
    filters: 'https://nandyalu.github.io/trailarr/user-guide/settings/profiles/filters/',
    plex: 'https://nandyalu.github.io/trailarr/user-guide/settings/profiles/settings/plex/',
    tmdb: 'https://nandyalu.github.io/trailarr/user-guide/settings/tmdb/',
  };

  // Disabled options
  protected readonly fileFormatsDisabled = computed(() => {
    let _profile = this.profile();
    let disabled: string[] = [];
    if (!_profile) {
      return disabled;
    }
    // Based on video resolution
    if (_profile.video_resolution === 0) {
      disabled.push('mp4');
      disabled.push('webm');
    }
    // Based on video formats
    switch (_profile.video_format) {
      case 'copy':
        disabled.push('mp4');
        disabled.push('webm');
        break;
      case 'h264':
      case 'h265':
        disabled.push('webm');
        break;
      case 'vp8':
      case 'vp9':
        disabled.push('mp4');
        break;
    }
    // Based on audio formats
    switch (_profile.audio_format) {
      case 'copy':
        disabled.push('mp4');
        disabled.push('webm');
        break;
      case 'aac':
      case 'ac3':
      case 'eac3':
      case 'flac':
        disabled.push('webm');
        break;
    }
    return disabled;
  });
  protected readonly videoFormatsDisabled = computed(() => {
    let _profile = this.profile();
    let disabled: string[] = [];
    if (!_profile) {
      return disabled;
    }
    // Based on video resolution
    if (_profile.video_resolution === 0) {
      disabled.push('h264');
      disabled.push('h265');
      disabled.push('vp8');
      disabled.push('vp9');
      disabled.push('av1');
    }
    // Based on file formats
    switch (_profile.file_format) {
      case 'mp4':
        disabled.push('vp8');
        disabled.push('vp9');
        break;
      case 'webm':
        disabled.push('h264');
        disabled.push('h265');
        break;
    }
    return disabled;
  });

  protected readonly audioFormatsDisabled = computed(() => {
    let _profile = this.profile();
    let disabled: string[] = [];
    if (!_profile) {
      return disabled;
    }
    // Based on video resolution
    if (_profile.video_resolution === 0) {
      disabled.push('aac');
      disabled.push('ac3');
      disabled.push('eac3');
      disabled.push('flac');
      disabled.push('opus');
    }
    // Based on file formats
    switch (_profile.file_format) {
      case 'webm':
        disabled.push('aac');
        disabled.push('ac3');
        disabled.push('eac3');
        disabled.push('flac');
        break;
    }
    return disabled;
  });

  protected readonly invalidFormatsWarning = computed(() => {
    let _profile = this.profile();
    if (!_profile) {
      return []; // No profile, no warnings
    }
    let warnings: string[] = [];
    // Check for invalid file format based on video resolution
    if (_profile.video_resolution === 0) {
      if (_profile.file_format !== 'mkv') {
        warnings.push('Video resolution "best" requires file format "mkv".');
      }
      if (_profile.video_format !== 'copy') {
        warnings.push('Video resolution "best" requires video format "copy".');
      }
      if (_profile.audio_format !== 'copy') {
        warnings.push('Video resolution "best" requires audio format "copy".');
      }
    }
    // Check for invalid file format based on video format
    switch (_profile.video_format) {
      case 'copy':
        if (_profile.file_format !== 'mkv') {
          warnings.push('Video format "copy" requires file format "mkv".');
        }
        break;
      case 'h264':
      case 'h265':
        if (_profile.file_format === 'webm') {
          warnings.push(`Video format "${_profile.video_format}" is not compatible with file format "webm".`);
        }
        break;
      case 'vp8':
      case 'vp9':
        if (_profile.file_format === 'mp4') {
          warnings.push(`Video format "${_profile.video_format}" is not compatible with file format "mp4".`);
        }
        break;
    }
    // Check for invalid file format based on audio format
    switch (_profile.audio_format) {
      case 'copy':
        if (_profile.file_format !== 'mkv') {
          warnings.push('Audio format "copy" requires file format "mkv".');
        }
        break;
      case 'aac':
      case 'ac3':
      case 'eac3':
      case 'flac':
        if (_profile.file_format === 'webm') {
          warnings.push(`Audio format "${_profile.audio_format}" is not compatible with file format "webm".`);
        }
        break;
    }
    return warnings;
  });

  isLoading: boolean = false;
  emptyCustomFilter = {
    id: -1,
    filter_name: '',
    filter_type: 'TRAILER',
    filters: [],
  } as CustomFilter;
  customFilter = computed(() => {
    let _profile = this.profile();
    if (_profile && _profile.customfilter) {
      return _profile.customfilter as unknown as CustomFilter;
    }
    return this.emptyCustomFilter;
  });

  setProfileIDeffect = effect(() => {
    let id = this.profileId();
    if (this.profileService.allProfiles.isLoading()) {
      console.log('Profile data is still loading. Waiting for it to complete.');
      return; // Wait until the profile data is loaded
    }
    if (!this.profileService.profileExists(id)) {
      console.warn(`Profile with ID '${id}' does not exist. Redirecting to profiles list.`);
      this.router.navigate(['/settings/profiles']);
      return;
    }
    this.profileService.selectedProfileId.set(id);
    if (id <= 0) {
      this.openFilterDialog();
    }
  });

  protected openFilterDialog(): void {
    // Open the dialog for adding or editing the filters
    this.editFilterDialogOpen.set(true);
  }

  /**
   * Handles the closure of the edit filter dialog.
   * Closes the dialog, reloads the profiles, and routes to the created profile.
   * @protected
   * @returns {void}
   */
  protected onFilterDialogClosed(id: number): void {
    this.editFilterDialogOpen.set(false);
    if (id != -1) {
      this.profileService.allProfiles.reload();
    }
  }

  private readonly deleteDialog = viewChild.required<ElementRef<HTMLDialogElement>>('deleteProfileDialog');
  private readonly copyProfileDialog = viewChild.required<ElementRef<HTMLDialogElement>>('copyProfileDialog');
  private readonly jsonEditDialog = viewChild.required<ElementRef<HTMLDialogElement>>('jsonEditDialog');

  protected closeDeleteDialog = () => this.deleteDialog().nativeElement.close();
  protected showDeleteDialog = () => this.deleteDialog().nativeElement.showModal();

  protected closeCopyProfileDialog = () => this.copyProfileDialog().nativeElement.close();
  protected showCopyProfileDialog = () => {
    let _name = this.profile()!.customfilter.filter_name + ' - Copy';
    this.newProfileName.set(_name);
    this.copyProfileDialog().nativeElement.showModal();
  };

  protected closeJsonEditDialog = () => this.jsonEditDialog().nativeElement.close();
  protected showJsonEditDialog = () => {
    this.profileJSON.set(JSON.stringify(this.profile(), null, 2));
    this.jsonEditDialog().nativeElement.showModal();
  };

  protected onConfirmCopy() {
    const newProfile = {
      ...this.profile(),
      id: null, // Reset ID for new profile
      customfilter: {
        ...this.customFilter(),
        filters: this.customFilter().filters.map((filter) => ({...filter, id: null})), // Deep copy filters
        filter_name: this.newProfileName(), // Use the new profile name
        id: null, // Reset ID for new custom filter
      },
    } as unknown as TrailerProfileCreate;
    console.log('Profile copied:', newProfile);
    this.profileService.createProfile(newProfile).subscribe((createdProfileId) => {
      if (createdProfileId) {
        this.closeCopyProfileDialog();
        this.router.navigate(['/settings/profiles', createdProfileId]);
      } else {
        console.error('Failed to create new profile. Please try again.');
      }
    });
  }

  /** Saves the export of this profile as a JSON file (Phase 10). */
  protected exportProfile() {
    const profile = this.profile();
    if (!profile) return;
    this.profileService.exportProfile(profile.id).subscribe({
      next: (data) => {
        const blob = new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'});
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `trailarr-profile-${profileFileName(profile.customfilter.filter_name)}.json`;
        link.click();
        // Some browsers start the download after click() returns.
        setTimeout(() => URL.revokeObjectURL(url));
      },
      error: (error) => {
        const detail = error.error?.detail;
        const reason = typeof detail === 'string' ? detail : '';
        this.websocketService.showToast(`Trailarr could not export the profile. ${reason}`.trim(), 'error');
      },
    });
  }

  protected onJsonEditSave() {
    try {
      const parsedProfile = JSON.parse(this.profileJSON());
      // Log the parsed profile for debugging
      console.log('Profile updated:', parsedProfile);
      this.profileService.updateProfile(parsedProfile).subscribe((success) => {
        if (success) {
          this.closeJsonEditDialog();
        }
        // Service will handle the success or error notification
      });
    } catch (error) {
      console.error('Invalid JSON format:', error);
      // Handle invalid JSON format error (e.g., show a notification)
    }
  }

  protected onConfirmDelete() {
    this.closeDeleteDialog();
    this.profileService.deleteProfile(this.profileId()).subscribe({
      next: () => {
        this.router.navigate(['/settings/profiles']);
      },
      error: () => {
        // Error toast already shown by the service
      },
    });
  }
}

/** A profile name as a safe file name: lower case, words joined by '-'. */
export function profileFileName(name: string): string {
  return (
    name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'profile'
  );
}
