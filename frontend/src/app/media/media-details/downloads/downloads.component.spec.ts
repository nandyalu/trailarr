import {provideHttpClient} from '@angular/common/http';
import {HttpTestingController, provideHttpClientTesting} from '@angular/common/http/testing';
import {ComponentFixture, TestBed} from '@angular/core/testing';
import {provideRouter} from '@angular/router';
import {Download} from 'src/app/models/media';
import {DownloadsComponent} from './downloads.component';

const fakeDownload: Download = {
  id: 42,
  path: '/media/movie/trailer.mkv',
  file_name: 'trailer.mkv',
  file_hash: 'abc123',
  size: 12345678,
  resolution: 1080,
  file_format: 'mkv',
  video_format: 'h264',
  audio_format: 'aac',
  audio_language: 'eng',
  subtitle_format: null,
  subtitle_language: null,
  duration: 120,
  youtube_id: 'dQw4w9WgXcQ',
  youtube_channel: 'Trailers',
  file_exists: true,
  profile_id: 0,
  ignored: false,
  video_type: 'trailer',
  tmdb_video: false,
  season_number: null,
  media_id: 7,
  added_at: new Date('2026-01-01T00:00:00Z'),
  updated_at: new Date('2026-01-01T00:00:00Z'),
};

// Reads the styles Angular injected into the document for this component.
function injectedStyles(): string {
  return Array.from(document.querySelectorAll('style'))
    .map((s) => s.textContent || '')
    .join('\n');
}

describe('DownloadsComponent', () => {
  let fixture: ComponentFixture<DownloadsComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [DownloadsComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();

    fixture = TestBed.createComponent(DownloadsComponent);
    fixture.componentRef.setInput('downloads', [fakeDownload]);
    fixture.detectChanges();
  });

  it('has instance', () => expect(fixture.componentInstance).toBeTruthy());

  // A download with no profile shows an assign button. The popover anchors to
  // it through the implicit anchor that popovertarget creates, so the button
  // must reference an existing popover.
  it('wires the assign-profile popover to its button', () => {
    const host: HTMLElement = fixture.nativeElement;
    expect(host.querySelector('button[popovertarget="assignProfilePopover42"]')).not.toBeNull();
    const popover = host.querySelector('#assignProfilePopover42');
    expect(popover).not.toBeNull();
    expect(popover!.getAttribute('popover')).toBe('auto');
    expect(popover!.classList.contains('popover')).toBe(true);
  });

  // Chromium 151+ does not resolve anchor() insets against the implicit
  // anchor, which left popovers at the viewport edge. The styles must anchor
  // popovers with position-area and clear the UA popover inset instead.
  it('anchors popovers with position-area, not anchor() insets', () => {
    const styles = injectedStyles();
    expect(styles).toMatch(/\.popover[^{]*\{[^}]*position-area:\s*block-end span-inline-end/);
    expect(styles).toMatch(/\.popover[^{]*\{[^}]*inset:\s*auto/);
    expect(styles).toMatch(/\.open-up[^{]*\{[^}]*position-area:\s*block-start span-inline-end/);
    expect(styles).not.toContain('anchor(');
  });

  // #787 review: the dropdown offered profiles that the server always refuses.
  describe('assignableProfiles', () => {
    const profiles = [
      {id: 1, for_movies: true, per_season: false},
      {id: 2, for_movies: false, per_season: false},
      {id: 3, for_movies: false, per_season: true},
    ];

    function assignable(isMovie: boolean | null, seasonNumber: number | null): number[] {
      const component = fixture.componentInstance;
      (component as any).allProfiles = () => profiles;
      fixture.componentRef.setInput('isMovie', isMovie);
      return component.assignableProfiles({...fakeDownload, season_number: seasonNumber}).map((p) => p.id);
    }

    it('lists movie profiles for a movie', () => expect(assignable(true, null)).toEqual([1]));
    it('lists whole-show profiles for a show video', () => expect(assignable(false, null)).toEqual([2]));
    it('lists per-season profiles for a season video', () => expect(assignable(false, 2)).toEqual([3]));
  });

  // A file found on disk that is not a trailer or extra (a special in an
  // Extras folder) can be ignored from the same dropdown.
  describe('ignore', () => {
    function optionTexts(): string[] {
      const host: HTMLElement = fixture.nativeElement;
      return Array.from(host.querySelectorAll('#assignProfilePopover42 .assign-dropdown-option')).map((b) => b.textContent!.trim());
    }

    it('offers Ignore for a download with no profile', () => {
      expect(optionTexts()).toContain('Ignore this file');
      const host: HTMLElement = fixture.nativeElement;
      expect(host.querySelector('.assign-profile-button')!.textContent).toContain('Unknown');
    });

    it('shows Ignored and offers Stop ignoring for an ignored download', () => {
      fixture.componentRef.setInput('downloads', [{...fakeDownload, ignored: true}]);
      fixture.detectChanges();
      const host: HTMLElement = fixture.nativeElement;
      expect(host.querySelector('.assign-profile-button')!.textContent).toContain('Ignored');
      expect(optionTexts()).toContain('Stop ignoring');
      expect(optionTexts()).not.toContain('Ignore this file');
    });

    it('sends the flag to the server', () => {
      const http = TestBed.inject(HttpTestingController);
      const popover = document.createElement('div');
      popover.hidePopover = () => undefined;
      fixture.componentInstance.setIgnored(fakeDownload, true, popover);
      const req = http.expectOne((r) => r.url.endsWith('/7/downloads/42/ignore'));
      expect(req.request.method).toBe('PUT');
      expect(req.request.params.get('ignored')).toBe('true');
      req.flush('ok');
    });
  });
});
