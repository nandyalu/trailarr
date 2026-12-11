import {ChangeDetectionStrategy, Component, computed, ElementRef, inject, signal, viewChild} from '@angular/core';
import {Router, RouterLink} from '@angular/router';
import {FilterType} from 'src/app/models/customfilter';
import {ProfileImportResult} from 'src/app/models/trailerprofile';
import {ProfileService} from 'src/app/services/profile.service';
import {WebsocketService} from 'src/app/services/websocket.service';
import {LoadIndicatorComponent} from 'src/app/shared/load-indicator';

@Component({
  selector: 'app-show-profiles',
  imports: [LoadIndicatorComponent, RouterLink],
  templateUrl: './show-profiles.component.html',
  styleUrl: './show-profiles.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ShowProfilesComponent {
  protected readonly profileService = inject(ProfileService);
  private readonly router = inject(Router);
  private readonly websocketService = inject(WebsocketService);

  private readonly createDialog = viewChild.required<ElementRef<HTMLDialogElement>>('createDialog');

  /** Name and media type of the new profile. The type comes first (Phase 10). */
  protected readonly newName = signal('');
  protected readonly newForMovies = signal(true);
  protected readonly creating = signal(false);
  /** The preset to start from. Empty for the default settings. */
  protected readonly newPresetKey = signal('');
  protected readonly newPreset = computed(() => this.profileService.presets.value().find((p) => p.key === this.newPresetKey()));

  protected openCreateDialog(): void {
    this.newName.set('');
    this.newForMovies.set(true);
    this.newPresetKey.set('');
    this.profileService.loadPresets();
    this.createDialog().nativeElement.showModal();
  }

  protected closeCreateDialog(): void {
    this.createDialog().nativeElement.close();
  }

  /** Creates the profile, disabled and with an empty filter, then opens it. */
  protected onConfirmCreate(): void {
    const name = this.newName().trim();
    if (!name || this.creating()) return;
    this.creating.set(true);
    this.profileService
      .createProfile({
        ...this.newPreset()?.settings,
        customfilter: {id: null, filter_type: FilterType.TRAILER, filter_name: name, filters: []},
        for_movies: this.newForMovies(),
        // A profile with no filter matches every item of its kind, so it
        // starts disabled: the person sets the filters first.
        enabled: false,
      })
      .subscribe((id) => {
        this.creating.set(false);
        if (id === null) return;
        this.closeCreateDialog();
        this.router.navigate(['/settings/profiles', id]);
      });
  }

  /** Creates a profile from an exported file, then opens it (Phase 10). */
  protected async onImportFile(input: HTMLInputElement): Promise<void> {
    const file = input.files?.[0];
    input.value = ''; // The same file can be picked again.
    if (!file) return;
    let data: unknown;
    try {
      data = JSON.parse(await file.text());
    } catch {
      this.websocketService.showToast(`The file '${file.name}' is not JSON. Pick a profile file that Trailarr exported.`, 'error');
      return;
    }
    this.profileService.importProfile(data).subscribe({
      next: (result) => {
        this.websocketService.showToast(importSummary(result), 'success');
        this.router.navigate(['/settings/profiles', result.profile.id]);
      },
      error: (error) => {
        // A 422 has a list of problems as its detail, not a sentence.
        const detail = error.error?.detail;
        const reason = typeof detail === 'string' ? detail : '';
        this.websocketService.showToast(`Trailarr could not import the profile. ${reason}`.trim(), 'error');
      },
    });
  }
}

/** The toast after an import: what it created, and what it did not know. */
export function importSummary(result: ProfileImportResult): string {
  const parts = [`Trailarr imported the profile '${result.profile.customfilter.filter_name}'.`];
  if (result.created_tags.length) {
    parts.push(`It created the tags: ${result.created_tags.join(', ')}.`);
  }
  if (result.ignored_fields.length) {
    parts.push(`It did not know these settings and left them out: ${result.ignored_fields.join(', ')}.`);
  }
  return parts.join(' ');
}
