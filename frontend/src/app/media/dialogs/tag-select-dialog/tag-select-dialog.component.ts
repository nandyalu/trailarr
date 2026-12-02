import {ChangeDetectionStrategy, Component, computed, ElementRef, inject, input, linkedSignal, output, signal, viewChild} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {firstValueFrom} from 'rxjs';
import {normalizeTagName, Tag, TAG_NAME_MAX_LENGTH, tagNameKey} from 'src/app/models/tag';
import {TagService} from 'src/app/services/tag.service';

/** A new tag, in the tag list of the Tag dialog. */
export const NEW_TAG_ID = 0;

/**
 * Picks the tag to put on media items, or to take off them (#491).
 *
 * In `tag` mode the user can also type the name of a new tag: the dialog
 * creates it and emits its id. A name that an existing tag has, in any
 * case, takes that tag.
 */
@Component({
  selector: 'app-tag-select-dialog',
  imports: [FormsModule],
  templateUrl: './tag-select-dialog.component.html',
  styleUrl: './tag-select-dialog.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class TagSelectDialogComponent {
  private readonly tagService = inject(TagService);

  /** `tag` puts the tag on the items, `untag` takes it off. */
  readonly mode = input<'tag' | 'untag'>('tag');
  /** How many items the action changes, for the text. */
  readonly itemCount = input<number>(0);
  /** In `untag` mode, the tag ids that the items have. Null lists every tag. */
  readonly offeredTagIds = input<readonly number[] | null>(null);

  readonly onSubmit = output<number>();
  readonly onClosed = output<void>();

  protected readonly NEW_TAG_ID = NEW_TAG_ID;
  protected readonly maxLength = TAG_NAME_MAX_LENGTH;

  /** The tags to choose from. */
  protected readonly tags = computed<Tag[]>(() => {
    const all = this.tagService.allTags.value();
    const offered = this.offeredTagIds();
    if (this.mode() === 'untag' && offered !== null) {
      const set = new Set(offered);
      return all.filter((tag) => set.has(tag.id));
    }
    return all;
  });

  /** The chosen tag. A new tag in `tag` mode when there are no tags.
   *
   * The tag list reloads on every media or tag change, also while the
   * dialog is open. The choice of the user stays while it is still in the
   * list, so a reload does not close the name box or switch the tag
   * (#769 review). */
  protected readonly selectedTagId = linkedSignal<Tag[], number>({
    source: this.tags,
    computation: (tags, previous) => {
      const chosen = previous?.value;
      if (chosen === NEW_TAG_ID && this.mode() === 'tag') return NEW_TAG_ID;
      if (chosen !== undefined && tags.some((tag) => tag.id === chosen)) return chosen;
      return tags[0]?.id ?? (this.mode() === 'tag' ? NEW_TAG_ID : -1);
    },
  });
  protected readonly newTagName = signal('');
  protected readonly error = signal('');
  protected readonly saving = signal(false);
  /** Set when the user closes the dialog. A tag that is still being
   * created is then not applied (#769 review). */
  private cancelled = false;

  protected readonly canConfirm = computed(() => {
    if (this.saving()) return false;
    if (this.selectedTagId() === NEW_TAG_ID) return normalizeTagName(this.newTagName()).length > 0;
    return this.selectedTagId() > 0;
  });

  private readonly dialog = viewChild.required<ElementRef<HTMLDialogElement>>('tagSelectDialog');

  ngAfterViewInit() {
    this.dialog().nativeElement.showModal();
  }

  protected async onConfirm(): Promise<void> {
    if (!this.canConfirm()) return;
    this.error.set('');
    let tagId = this.selectedTagId();
    if (tagId === NEW_TAG_ID) {
      const name = normalizeTagName(this.newTagName());
      // A name that a tag has already, in any case, is that tag (W5).
      const existing = this.tagService.allTags.value().find((tag) => tagNameKey(tag.name) === tagNameKey(name));
      if (existing) {
        tagId = existing.id;
      } else {
        this.saving.set(true);
        try {
          tagId = (await firstValueFrom(this.tagService.createTag(name))).id;
        } catch (e: any) {
          this.error.set(e?.error?.detail || 'Could not create the tag.');
          this.saving.set(false);
          return;
        }
        this.saving.set(false);
      }
    }
    // The user closed the dialog while the tag was created: the tag stays
    // in the list, but the items do not get it.
    if (this.cancelled) return;
    this.onSubmit.emit(tagId);
    this.dialog().nativeElement.close();
  }

  protected onCancel(): void {
    this.cancelled = true;
    this.onClosed.emit();
    this.dialog().nativeElement.close();
  }
}
