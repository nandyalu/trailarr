/**
 * The known-videos calls of MediaService — Phase 8.
 *
 * These pin the URL shape and the way the YouTube id travels, because the
 * backend reads `yt_id` as a query parameter and a body would be dropped
 * without any error.
 */
import {HttpTestingController, provideHttpClientTesting} from '@angular/common/http/testing';
import {provideHttpClient} from '@angular/common/http';
import {TestBed} from '@angular/core/testing';
import {provideRouter} from '@angular/router';
import {MediaVideo} from '../models/media';
import {MediaService} from './media.service';

describe('MediaService known videos', () => {
  let service: MediaService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(MediaService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    // Media resources fire their own requests; only assert on ours.
    http.verify({ignoreCancelled: true});
  });

  it('reads the known videos of a media item', () => {
    const videos: Partial<MediaVideo>[] = [{video_id: 'aaa', source: 'tmdb'}];
    let received: MediaVideo[] | undefined;

    service.getMediaVideos(7).subscribe((v) => (received = v));

    const request = http.expectOne('api/v1/media/7/videos');
    expect(request.request.method).toBe('GET');
    request.flush(videos);
    expect(received?.[0].video_id).toBe('aaa');
  });

  it('sends the YouTube id as a query parameter when adding', () => {
    service.addMediaVideo(7, 'https://www.youtube.com/watch?v=abc12345678').subscribe();

    const request = http.expectOne((r) => r.url === 'api/v1/media/7/videos' && r.method === 'POST');
    expect(request.request.params.get('yt_id')).toBe('https://www.youtube.com/watch?v=abc12345678');
    request.flush({});
  });

  it('sends the type as a query parameter when adding a featurette', () => {
    service.addMediaVideo(7, 'abc12345678', 'it', 'featurette').subscribe();

    const request = http.expectOne((r) => r.url === 'api/v1/media/7/videos' && r.method === 'POST');
    expect(request.request.params.get('video_type')).toBe('featurette');
    expect(request.request.params.get('language')).toBe('it');
    request.flush({});
  });

  it('omits the type for a trailer, the backend default', () => {
    service.addMediaVideo(7, 'abc12345678', '', 'trailer').subscribe();

    const request = http.expectOne((r) => r.url === 'api/v1/media/7/videos' && r.method === 'POST');
    expect(request.request.params.has('video_type')).toBe(false);
    expect(request.request.params.has('language')).toBe(false);
    request.flush({});
  });

  it('sends the video id as a query parameter when removing', () => {
    service.deleteMediaVideo(7, 'abc12345678').subscribe();

    const request = http.expectOne((r) => r.url === 'api/v1/media/7/videos' && r.method === 'DELETE');
    expect(request.request.params.get('video_id')).toBe('abc12345678');
    request.flush({});
  });

  it('sends the season when removing a video of one season', () => {
    service.deleteMediaVideo(7, 'abc12345678', 2).subscribe();

    const request = http.expectOne((r) => r.url === 'api/v1/media/7/videos' && r.method === 'DELETE');
    expect(request.request.params.get('season')).toBe('2');
    request.flush({});
  });

  it('sends no season for the video of the whole show', () => {
    service.deleteMediaVideo(7, 'abc12345678').subscribe();

    const request = http.expectOne((r) => r.url === 'api/v1/media/7/videos' && r.method === 'DELETE');
    expect(request.request.params.has('season')).toBe(false);
    request.flush({});
  });

  it('safely encodes malformed legacy video ids containing slashes, pluses, and query chars when removing', () => {
    const legacy = 'yt-dlp -f "bestvideo+bestaudio/best" -o "input.%(ext)s" --no-warnings https://www.youtube.com/watch?v=gCBDaA3eo18';
    service.deleteMediaVideo(7, legacy).subscribe();

    const request = http.expectOne((r) => r.url === 'api/v1/media/7/videos' && r.method === 'DELETE');
    expect(request.request.params.get('video_id')).toBe(legacy);
    expect(request.request.urlWithParams).toContain('bestvideo%2Bbestaudio');
    request.flush({});
  });
});
