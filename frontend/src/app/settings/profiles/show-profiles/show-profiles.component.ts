import {ChangeDetectionStrategy, Component, ElementRef, inject, signal, viewChild} from '@angular/core';
import {Router, RouterLink} from '@angular/router';
import {FilterType} from 'src/app/models/customfilter';
import {ProfileService} from 'src/app/services/profile.service';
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

  private readonly createDialog = viewChild.required<ElementRef<HTMLDialogElement>>('createDialog');

  /** Name and media type of the new profile. The type comes first (Phase 10). */
  protected readonly newName = signal('');
  protected readonly newForMovies = signal(true);
  protected readonly creating = signal(false);

  protected openCreateDialog(): void {
    this.newName.set('');
    this.newForMovies.set(true);
    this.createDialog().nativeElement.showModal();
  }

  protected closeCreateDialog(): void {
    this.createDialog().nativeElement.close();
  }

  /** Creates the profile with an empty filter, then opens it. */
  protected onConfirmCreate(): void {
    const name = this.newName().trim();
    if (!name || this.creating()) return;
    this.creating.set(true);
    this.profileService
      .createProfile({
        customfilter: {id: null, filter_type: FilterType.TRAILER, filter_name: name, filters: []},
        for_movies: this.newForMovies(),
      })
      .subscribe((id) => {
        this.creating.set(false);
        if (id === null) return;
        this.closeCreateDialog();
        this.router.navigate(['/settings/profiles', id]);
      });
  }
}
