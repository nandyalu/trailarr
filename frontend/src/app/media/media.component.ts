import {httpResource} from '@angular/common/http';
import {ChangeDetectionStrategy, Component, computed, effect, ElementRef, inject, OnInit, signal, viewChild} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {Router, RouterLink, RouterState} from '@angular/router';
import {environment} from '../../environment';
import {mapPendingSummary, PendingSummary, PendingSummaryItem} from '../models/pending';
import {CustomfilterService} from '../services/customfilter.service';
import {MediaService} from '../services/media.service';
import {SettingsService} from '../services/settings.service';
import {LoadIndicatorComponent} from '../shared/load-indicator';
import {EditHeaderComponent} from './headers/edit-header/edit-header.component';
import {NormalHeaderComponent} from './headers/normal-header/normal-header.component';
import {ExpandedComponent} from './media-cards/expanded/expanded.component';
import {PosterComponent} from './media-cards/poster/poster.component';
import {TableComponent} from './media-cards/table/table.component';

@Component({
  selector: 'app-media',
  imports: [EditHeaderComponent, ExpandedComponent, FormsModule, LoadIndicatorComponent, NormalHeaderComponent, PosterComponent, RouterLink, TableComponent],
  templateUrl: './media.component.html',
  styleUrl: './media.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class MediaComponent implements OnInit {
  private readonly customfilterService = inject(CustomfilterService);
  private readonly mediaService = inject(MediaService);
  private readonly settingsService = inject(SettingsService);
  private readonly router = inject(Router);

  // Signals from Media Service
  protected readonly moviesOnly = this.mediaService.moviesOnly;
  protected readonly filteredSortedMedia = this.mediaService.filteredSortedMedia;
  protected readonly inEditMode = this.mediaService.inEditMode;
  protected readonly selectedView = this.mediaService.selectedView;
  protected readonly unknownProfileCount = this.mediaService.unknownProfileCount;
  protected readonly failingCount = this.mediaService.failingCount;
  protected readonly unmonitoredUpgradesDismissed = this.mediaService.unmonitoredUpgradesDismissed;
  protected readonly selectedFilter = this.mediaService.selectedFilter;

  // Signals in this component
  protected readonly isLoading = signal<boolean>(true);

  /** True on Home when the library has media but none of it has a trailer
   * yet, as right after the setup guide. Home lists only media that has a
   * trailer, so its usual empty text ("no match for the filter") is wrong
   * there. */
  protected readonly waitingForTrailers = computed(
    () => this.moviesOnly() === null && this.selectedFilter() === 'all' && this.mediaService.mediaResource.value().length > 0,
  );

  /** Preview mode (Phase 3): automatic downloads are disabled — show the
   * banner with the would-download list. */
  protected readonly previewMode = computed(() => this.settingsService.settings()?.downloads_enabled === false);
  protected readonly pendingSummaryResource = httpResource<PendingSummary | null>(
    () => (this.previewMode() ? {url: environment.apiUrl + environment.media + 'pending', params: {limit: 500}} : undefined),
    {
      defaultValue: null,
      parse: (response) => (response ? mapPendingSummary(response) : null),
    },
  );
  private readonly previewDialog = viewChild<ElementRef<HTMLDialogElement>>('previewDialog');

  protected openPreviewDialog() {
    this.pendingSummaryResource.reload();
    this.previewDialog()?.nativeElement.showModal();
  }

  protected closePreviewDialog() {
    this.previewDialog()?.nativeElement.close();
  }

  /** Applies the 'Unknown Profile' quick filter from the review banner */
  protected reviewUnknownProfiles() {
    this.mediaService.selectedFilter.set('unknown_profile');
  }

  /** Applies the 'Failing Downloads' quick filter from its review banner */
  protected reviewFailingDownloads() {
    this.mediaService.selectedFilter.set('failing_downloads');
  }

  // The unmonitored items that Upgrade To TMDB Trailer skips (#707).
  protected readonly unmonitoredUpgrades = this.mediaService.unmonitoredUpgradesResource.value;
  protected readonly unmonitoredUpgradeCount = computed(() => this.unmonitoredUpgrades().media_ids.length);
  /** The banner asks before it monitors anything. */
  protected readonly confirmingMonitor = signal(false);
  protected readonly monitoringUpgrades = signal(false);

  /** Monitors the items in the banner. The download task then replaces
   * their trailers on its next run. Trailarr does this only when the user
   * confirms: monitoring belongs to the user. */
  protected monitorUnmonitoredUpgrades() {
    const ids = this.unmonitoredUpgrades().media_ids;
    if (ids.length === 0) return;
    this.monitoringUpgrades.set(true);
    this.mediaService.batchUpdate(ids, 'monitor').subscribe({
      next: () => {
        this.monitoringUpgrades.set(false);
        this.confirmingMonitor.set(false);
        this.mediaService.unmonitoredUpgradesResource.reload();
      },
      error: () => {
        // The backend sends the error as a toast.
        this.monitoringUpgrades.set(false);
      },
    });
  }

  protected dismissUnmonitoredUpgrades() {
    this.confirmingMonitor.set(false);
    this.mediaService.dismissUnmonitoredUpgrades();
  }

  /** What the preview list says a pending pair would do. An upgrade item
   * has a trailer, so it says "replace", and why. */
  protected previewReason(item: PendingSummaryItem): string {
    if (item.reason === 'backoff') return 'backing off';
    if (item.reason === 'awaiting_tmdb') return 'waits for TMDB';
    if (!item.upgrade) return 'would download';
    return item.upgrade_state === 'replace_unknown' ? 'would replace, video unknown' : 'would replace, not a TMDB video';
  }

  ngOnInit() {
    this.isLoading.set(true);
    const state: RouterState = this.router.routerState;
    const currentRoute = state.snapshot.url.toLowerCase();
    // let type = this.route.snapshot.url[0].path;
    switch (currentRoute) {
      case '/movies':
        this.moviesOnly.set(true);
        break;
      case '/series':
        this.moviesOnly.set(false);
        break;
      default:
        this.moviesOnly.set(null);
    }
  }

  // Effects for reacting to changes
  effect1 = effect(() => {
    const mediaList = this.mediaService.mediaResource.value();
    // Home lists only media with a download. Until the downloads arrive
    // the first time, Home would show "No trailers yet." for a moment.
    const downloadsArriving = this.mediaService.mediaDownloadsResource.status() === 'loading';
    if ((mediaList.length || !this.mediaService.mediaResource.isLoading()) && !downloadsArriving) {
      this.isLoading.set(false);
    }
    this.customfilterService.moviesOnly.set(this.moviesOnly());
  });
}
