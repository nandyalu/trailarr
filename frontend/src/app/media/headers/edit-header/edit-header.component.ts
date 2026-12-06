import {ChangeDetectionStrategy, Component, ElementRef, inject, viewChild, ViewContainerRef} from '@angular/core';
import {MediaService} from 'src/app/services/media.service';
import {ProfileService} from 'src/app/services/profile.service';
import {WebsocketService} from 'src/app/services/websocket.service';
import {ProfileSelectDialogComponent} from '../../dialogs/profile-select-dialog/profile-select-dialog.component';
import {TagSelectDialogComponent} from '../../dialogs/tag-select-dialog/tag-select-dialog.component';

@Component({
  selector: 'app-edit-header',
  imports: [],
  templateUrl: './edit-header.component.html',
  styleUrl: './edit-header.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EditHeaderComponent {
  protected readonly mediaService = inject(MediaService);
  protected readonly webSocketService = inject(WebsocketService);
  private readonly profileService = inject(ProfileService);
  private viewContainerRef = inject(ViewContainerRef);

  // Signals from Media Service
  protected readonly checkedMediaIDs = this.mediaService.checkedMediaIDs;
  protected readonly filteredSortedMedia = this.mediaService.filteredSortedMedia;
  protected readonly inEditMode = this.mediaService.inEditMode;

  selectAll(): void {
    this.checkedMediaIDs.set(this.filteredSortedMedia().map((media) => media.id));
  }

  clearSelection(): void {
    // Clear the selection of media items
    this.checkedMediaIDs.set([]);
  }

  /**
   * Opens the dialog that picks a tag, then puts it on the selected items or
   * takes it off them, in one request (#491, wargame W2).
   */
  openTagSelectDialog(mode: 'tag' | 'untag'): void {
    const ids = this.checkedMediaIDs();
    if (ids.length === 0) {
      this.webSocketService.showToast('Select at least one media item.', 'Error');
      return;
    }
    const dialogRef = this.viewContainerRef.createComponent(TagSelectDialogComponent);
    dialogRef.setInput('mode', mode);
    dialogRef.setInput('itemCount', ids.length);
    if (mode === 'untag') {
      // Offer only the tags that the selected items have.
      const selected = new Set(ids);
      const offered = new Set<number>();
      for (const media of this.mediaService.combinedMedia()) {
        if (selected.has(media.id)) media.tag_ids.forEach((id) => offered.add(id));
      }
      dialogRef.setInput('offeredTagIds', [...offered]);
    }
    dialogRef.instance.onSubmit.subscribe((tagId: number) => {
      this.batchUpdate(mode, -1, tagId);
      setTimeout(() => dialogRef.destroy(), 3000);
    });
    dialogRef.instance.onClosed.subscribe(() => {
      setTimeout(() => dialogRef.destroy(), 3000);
    });
  }

  openProfileSelectDialog(): void {
    // Open the dialog for selecting a profile
    const dialogRef = this.viewContainerRef.createComponent(ProfileSelectDialogComponent);
    // A per-season profile needs a season of each series, so a batch
    // cannot use it (Phase 10). The backend refuses it too.
    dialogRef.setInput(
      'profiles',
      this.profileService.allProfiles.value().filter((profile) => !profile.per_season),
    );
    dialogRef.instance.onSubmit.subscribe((profileId: number) => {
      // Handle the profile selection
      this.batchUpdate('download', profileId); // Perform the batch update action
      setTimeout(() => {
        dialogRef.destroy(); // Destroy the dialog component after use
      }, 3000);
    });
    dialogRef.instance.onClosed.subscribe(() => {
      // Handle dialog close
      setTimeout(() => {
        dialogRef.destroy(); // Destroy the dialog component after use
      }, 3000);
    });
  }

  /**
   * Handles the batch update action for the selected media items.
   *
   * @param {string} action
   * The action to perform on the selected media items. Available actions are:
   * - `monitor`: Monitor the selected media items.
   * - `unmonitor`: Unmonitor the selected media items.
   * - `delete`: Delete the trailers for the selected media items.
   * - `download`: Download the trailers for the selected media items.
   * @param {number} profileID
   * The ID of the profile to use for the download action. \
   * Defaults to `-1` if not provided. \
   * Only required for `download` action.
   * @returns {void}
   */
  readonly deleteConfirmDialog = viewChild.required<ElementRef<HTMLDialogElement>>('deleteConfirmDialog');

  showDeleteConfirmDialog(): void {
    this.deleteConfirmDialog().nativeElement.showModal();
  }

  closeDeleteConfirmDialog(): void {
    this.deleteConfirmDialog().nativeElement.close();
  }

  onConfirmBatchDelete(): void {
    this.closeDeleteConfirmDialog();
    this.batchUpdate('delete');
  }

  batchUpdate(action: string, profileID: number = -1, tagID: number | null = null): void {
    this.webSocketService.showToast(`Batch update: ${action} ${this.checkedMediaIDs().length} items`);
    this.mediaService.batchUpdate(this.checkedMediaIDs(), action, profileID, tagID).subscribe(() => {
      this.mediaService.refreshContent(); // Fetch updated media items
    });
    this.checkedMediaIDs.set([]);
  }
}
