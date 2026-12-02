import {ChangeDetectionStrategy, Component, ElementRef, inject, signal, viewChild} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {firstValueFrom} from 'rxjs';
import {normalizeTagName, Tag, TAG_NAME_MAX_LENGTH} from 'src/app/models/tag';
import {TagService} from 'src/app/services/tag.service';
import {WebsocketService} from 'src/app/services/websocket.service';

/**
 * Settings → Tags (#491): create, rename and delete the tags that the user
 * puts on media items. A view that filters on a tag keeps working after a
 * rename, because it stores the tag id. After a delete it matches nothing.
 */
@Component({
  selector: 'app-tags',
  imports: [FormsModule],
  templateUrl: './tags.component.html',
  styleUrl: './tags.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class TagsComponent {
  private readonly tagService = inject(TagService);
  private readonly webSocketService = inject(WebsocketService);

  protected readonly tags = this.tagService.allTags.value;
  protected readonly isLoading = this.tagService.allTags.isLoading;
  protected readonly maxLength = TAG_NAME_MAX_LENGTH;

  /** The name in the Add field. Signals, not plain fields: the app is
   * zoneless, so clearing a plain field after an await did not render. */
  protected readonly newName = signal('');
  /** The tag being renamed, and its new name. */
  protected readonly editingId = signal<number | null>(null);
  protected readonly editName = signal('');
  /** The tag that the delete dialog asks about. */
  protected readonly deleting = signal<Tag | null>(null);
  protected readonly busy = signal(false);

  private readonly deleteDialog = viewChild.required<ElementRef<HTMLDialogElement>>('deleteTagDialog');

  protected reload(): void {
    this.tagService.allTags.reload();
  }

  protected async create(): Promise<void> {
    const name = normalizeTagName(this.newName());
    if (!name || this.busy()) return;
    if (await this.run(() => firstValueFrom(this.tagService.createTag(name)), 'Could not create the tag.')) {
      this.newName.set('');
    }
  }

  protected startRename(tag: Tag): void {
    this.editingId.set(tag.id);
    this.editName.set(tag.name);
  }

  protected cancelRename(): void {
    this.editingId.set(null);
  }

  protected async saveRename(tag: Tag): Promise<void> {
    // Enter twice sent two renames (#769 review).
    if (this.busy()) return;
    const name = normalizeTagName(this.editName());
    if (!name || name === tag.name) {
      this.cancelRename();
      return;
    }
    if (await this.run(() => firstValueFrom(this.tagService.renameTag(tag.id, name)), 'Could not rename the tag.')) {
      this.cancelRename();
    }
  }

  protected askDelete(tag: Tag): void {
    this.deleting.set(tag);
    this.deleteDialog().nativeElement.showModal();
  }

  protected closeDeleteDialog(): void {
    this.deleteDialog().nativeElement.close();
    this.deleting.set(null);
  }

  protected async confirmDelete(): Promise<void> {
    const tag = this.deleting();
    if (!tag || this.busy()) return;
    await this.run(() => firstValueFrom(this.tagService.deleteTag(tag.id)), 'Could not delete the tag.');
    this.closeDeleteDialog();
  }

  /** Runs one request. The backend broadcasts the success message and the
   * reload, so only a failure needs a toast here. */
  private async run(request: () => Promise<unknown>, failure: string): Promise<boolean> {
    this.busy.set(true);
    try {
      await request();
      return true;
    } catch (error: any) {
      this.webSocketService.showToast(error?.error?.detail || failure, 'Error');
      return false;
    } finally {
      this.busy.set(false);
      this.tagService.allTags.reload();
    }
  }
}
