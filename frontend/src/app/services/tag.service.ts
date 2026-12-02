import {HttpClient, httpResource} from '@angular/common/http';
import {computed, inject, Injectable} from '@angular/core';
import {takeUntilDestroyed} from '@angular/core/rxjs-interop';
import {Observable} from 'rxjs';
import {environment} from 'src/environment';
import {Tag} from '../models/tag';
import {WebsocketService} from './websocket.service';

/**
 * The tags that the user puts on media items (#491). Tags are user-owned:
 * only the user creates, renames, deletes or applies them.
 */
@Injectable({
  providedIn: 'root',
})
export class TagService {
  private readonly http = inject(HttpClient);
  private readonly webSocketService = inject(WebsocketService);
  private readonly tagsUrl = environment.apiUrl + environment.tags;

  /** Every tag, by name, with the number of media items that have it. */
  readonly allTags = httpResource<Tag[]>(() => this.tagsUrl, {defaultValue: []});

  /** Tag id -> tag name. */
  readonly tagNames = computed(() => new Map(this.allTags.value().map((tag) => [tag.id, tag.name])));

  constructor() {
    this.webSocketService.toastMessage.pipe(takeUntilDestroyed()).subscribe((msg) => {
      // A tag change says 'tags'. A media change can change the counts.
      const reload = msg.reload ?? '';
      if (reload.includes('tags') || reload.includes('media')) {
        this.allTags.reload();
      }
    });
  }

  createTag(name: string): Observable<Tag> {
    return this.http.post<Tag>(this.tagsUrl, {name});
  }

  renameTag(id: number, name: string): Observable<Tag> {
    return this.http.put<Tag>(`${this.tagsUrl}${id}`, {name});
  }

  deleteTag(id: number): Observable<string> {
    return this.http.delete<string>(`${this.tagsUrl}${id}`);
  }
}
