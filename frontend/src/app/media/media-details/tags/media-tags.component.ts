import {ChangeDetectionStrategy, Component, computed, inject, input, signal} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {catchError, firstValueFrom, of} from 'rxjs';
import {normalizeTagName, Tag, TAG_NAME_MAX_LENGTH, tagNameKey} from 'src/app/models/tag';
import {MediaService} from 'src/app/services/media.service';
import {TagService} from 'src/app/services/tag.service';
import {WebsocketService} from 'src/app/services/websocket.service';

/**
 * The tags of one media item on its details page (#491): a chip for each
 * tag with a remove button, and an Add Tag popover that lists the tags the
 * item does not have and takes the name of a new one.
 */
@Component({
  selector: 'app-media-tags',
  imports: [FormsModule],
  templateUrl: './media-tags.component.html',
  styleUrl: './media-tags.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class MediaTagsComponent {
  private readonly mediaService = inject(MediaService);
  private readonly tagService = inject(TagService);
  private readonly webSocketService = inject(WebsocketService);

  readonly mediaId = input.required<number>();
  readonly tagIds = input.required<readonly number[]>();

  /** The tags on this item, by name. */
  protected readonly itemTags = computed<Tag[]>(() => {
    const ids = new Set(this.tagIds());
    return this.tagService.allTags.value().filter((tag) => ids.has(tag.id));
  });

  /** The tags that the Add Tag popover offers: the ones this item lacks. */
  protected readonly addableTags = computed<Tag[]>(() => {
    const ids = new Set(this.tagIds());
    return this.tagService.allTags.value().filter((tag) => !ids.has(tag.id));
  });

  /** The name typed into the Add Tag popover. A signal: the app is
   * zoneless, so clearing a plain field after an await did not render. */
  protected readonly newTagName = signal('');
  /** One popover id for each instance, so two of these never collide. */
  protected readonly popoverId = computed(() => `addTagPopover-${this.mediaId()}`);
  protected readonly tagNameMaxLength = TAG_NAME_MAX_LENGTH;
  /** True while a tag change for this item is on its way. */
  protected readonly tagBusy = signal(false);

  /** Puts a tag on this item. */
  protected addTag(tagId: number, popover?: HTMLElement): void {
    if (this.tagBusy()) return;
    popover?.hidePopover();
    this.changeTag('tag', tagId, this.mediaId());
  }

  /** Takes a tag off this item. */
  protected removeTag(tagId: number): void {
    if (this.tagBusy()) return;
    this.changeTag('untag', tagId, this.mediaId());
  }

  /** Creates the tag typed into the popover, or finds it when a tag has
   * that name in any case (W5), then puts it on this item. */
  protected async createAndAddTag(popover?: HTMLElement): Promise<void> {
    const name = normalizeTagName(this.newTagName());
    if (!name || this.tagBusy()) return;
    // The item that is open now. The user can move to the next item while
    // the tag is created, and the tag must not go there (#769 review).
    const mediaId = this.mediaId();
    const existing = this.tagService.allTags.value().find((tag) => tagNameKey(tag.name) === tagNameKey(name));
    let tagId = existing?.id;
    if (tagId === undefined) {
      this.tagBusy.set(true);
      try {
        tagId = (await firstValueFrom(this.tagService.createTag(name))).id;
      } catch (error: any) {
        this.webSocketService.showToast(error?.error?.detail || 'Could not create the tag.', 'Error');
        this.tagBusy.set(false);
        return;
      }
      this.tagBusy.set(false);
    }
    this.newTagName.set('');
    popover?.hidePopover();
    this.changeTag('tag', tagId, mediaId);
  }

  /** Changes the tag on the given item: the item that was open when the
   * user clicked, even if they moved on since. */
  private changeTag(action: 'tag' | 'untag', tagId: number, mediaId: number): void {
    this.tagBusy.set(true);
    this.mediaService
      .batchUpdate([mediaId], action, -1, tagId)
      .pipe(
        catchError((error) => {
          // The server broadcasts its own error toast. Show one here only
          // when the request did not reach it (#769 review).
          if (!error?.status) {
            this.webSocketService.showToast('Could not change the tags.', 'Error');
          }
          return of(null);
        }),
      )
      .subscribe(() => {
        this.tagBusy.set(false);
        this.mediaService.refreshContent();
      });
  }
}
