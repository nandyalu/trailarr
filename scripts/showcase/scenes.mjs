// The scenes of the showcase video, in two parts.
//   part-a: a fresh Trailarr: the problem, then the setup guide.
//   part-b: a Trailarr with a full library: what it does from day to day.

import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const APP = 'http://localhost:7891';
const PLEX = 'http://localhost:32400';
const LOGO = `${APP}/assets/logos/trailarr-full.svg`;

const apiKey = (app) =>
  readFileSync(join(HERE, '.data', app, 'config.xml'), 'utf8').match(/<ApiKey>([^<]+)<\/ApiKey>/)[1];

/** The Plex Web page of a movie or show, found by its title. */
async function plexPage(title) {
  const identity = await (await fetch(`${PLEX}/identity`)).text();
  const server = identity.match(/machineIdentifier="([^"]+)"/)[1];
  for (const section of [1, 2]) {
    const xml = await (await fetch(`${PLEX}/library/sections/${section}/all`)).text();
    const esc = title.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const m = xml.match(new RegExp(`ratingKey="(\\d+)"[^>]*title="${esc}"`));
    if (m) return `${PLEX}/web/index.html#!/server/${server}/details?key=${encodeURIComponent(`/library/metadata/${m[1]}`)}`;
  }
  throw new Error(`Plex has no item '${title}'.`);
}

/** Plex Web asks for a sign-in and shows a claim notice once. Get past both before recording. */
/** Trailarr keeps filters and views in localStorage. Start each take from the defaults. */
async function resetTrailarrStorage(s) {
  await s.page.goto(`${APP}/`, { waitUntil: 'networkidle' }).catch(() => {});
  await s.page.evaluate(() => localStorage.clear());
}

async function preparePlex(s) {
  // Start from a clean Plex Web: no play queue or mini player from an earlier take.
  await s.page.goto(`${PLEX}/web/index.html`, { waitUntil: 'domcontentloaded' }).catch(() => {});
  await s.page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
  await s.page.goto(`${PLEX}/web/index.html#!/setup/?forwardUrl=${encodeURIComponent(`${PLEX}/web/index.html`)}`, {
    waitUntil: 'networkidle',
  }).catch(() => {});
  await s.wait(4000);
  const finish = s.page.getByText('Finish Setup');
  if (await finish.count()) {
    await finish.click();
    await s.wait(3000);
  }
  // A details page shows the claim notice once. Close it now, not on camera.
  await openPlex(s, 'Dune: Part Two');
}

/** Open a Plex Web page, and close the claim notice if Plex shows it. */
async function openPlex(s, title) {
  for (let i = 0; i < 2; i++) {
    await s.page.goto(await plexPage(title), { waitUntil: 'networkidle' }).catch(() => {});
    await s.wait(3000);
    const dismiss = s.page.getByText("Don't show this again");
    if (!(await dismiss.count())) break;
    await dismiss.click();
    await s.wait(1500);
  }
  await s.overlay('cursorTo', s.cursor.x, s.cursor.y);
}

/** Wait on a Plex page until it shows the trailer button. Plex adds a new
 * trailer a few seconds after Trailarr tells it to scan. */
async function openPlexTrailer(s, title, timeoutMs = 120000) {
  const until = Date.now() + timeoutMs;
  while (true) {
    await openPlex(s, title);
    const button = s.page.locator('button[aria-label="Play Trailer"]');
    if (await button.count()) return;
    if (Date.now() > until) throw new Error(`Plex shows no trailer for '${title}'.`);
    await s.wait(5000);
  }
}

const LOVE = `<p class="love">Made with <span>&#10084;</span> by nandyalu</p>`;

const titleCard = `
  <div>
    <img src="${LOGO}" alt="">
    <h1>Trailers for your whole library</h1>
    <p>Movies and series from Radarr, Sonarr and Plex</p>
    ${LOVE}
  </div>`;

const outroCard = `
  <div>
    <img src="${LOGO}" alt="">
    <h1>Free and open source</h1>
    <div class="links">
      <div><b>Docs</b> &nbsp; nandyalu.github.io/trailarr</div>
      <div><b>GitHub</b> &nbsp; github.com/nandyalu/trailarr</div>
      <div><b>Discord</b> &nbsp; discord.gg/KKPr5kQEzQ</div>
    </div>
    ${LOVE}
  </div>`;

const sectionCard = (n, title, bullets) => `
  <div>
    <p class="kicker">${String(n).padStart(2, '0')}</p>
    <h1>${title}</h1>
    <ul>${bullets.map((b) => `<li>${b}</li>`).join('')}</ul>
  </div>`;

const SECTION_MS = 3800;

/** A section card between topics: a title and a few bullets, with no voice.
 * `under` gets the next page ready below the card, inside a cut. */
async function section(s, n, title, bullets, under) {
  await s.card(sectionCard(n, title, bullets));
  await s.wait(SECTION_MS);
  if (under) {
    s.cut();
    await under();
    s.resume();
  }
  await s.clearCard();
  await s.wait(600);
}

export const parts = {
  async 'part-a'(s) {
    await s.open(`${APP}/setup`);
    await resetTrailarrStorage(s);
    await preparePlex(s);
    await openPlex(s, 'Dune: Part Two');
    await s.overlay('black', true);
    await s.card(titleCard);
    await s.startRecording();

    // Title
    await s.wait(600);
    await s.say('intro', { gap: 1400 });
    await s.clearCard();
    await s.wait(500);

    // The problem: Plex has the movie, but no trailer.
    let line = s.say('problem');
    await s.hover('button:has-text("Play")', 900);
    await s.wait(500);
    await s.callout('button:has-text("Play")', 'No trailer', { side: 'right', pad: 10 });
    await line;
    await s.wait(600);
    await s.clearCallouts();

    // The setup guide.
    await section(s, 1, 'Set up in two minutes', ['Connect your library', 'Add a free TMDB key', 'See what downloads first'], () =>
      s.goto(`${APP}/setup`),
    );
    line = s.say('welcome');
    await s.wait(700);
    await s.callout('.setup-step', null, { pad: 4 });
    await line;
    await s.clearCallouts();
    line = s.say('again');
    await s.wait(300);
    await s.callout('.setup-note', 'Open it again at /setup', { side: 'bottom' });
    await line;
    await s.clearCallouts();
    await s.click('button:has-text("Continue")');

    // Connect Radarr.
    line = s.say('connect');
    await s.click('a:has-text("Add a connection")', { pause: 900 });
    await s.type('#name', 'Radarr');
    await s.type('#url', 'http://localhost:7878', { delay: 30 });
    await s.type('#apiKey', apiKey('radarr'), { delay: 12, mask: true });
    await s.click('#test', { pause: 900 });
    await line;
    // The test finds the Radarr root folder and asks where Trailarr sees it.
    await s.callout('input[placeholder="Trailarr Internal Path"]', 'Where Trailarr sees it', { side: 'top' });
    await s.type('input[placeholder="Trailarr Internal Path"]', '/media/movies/', { delay: 40 });
    await s.clearCallouts();
    await s.click('#test', { pause: 600 });
    s.cut();
    await s.page.locator('#submit').waitFor({ state: 'visible', timeout: 20000 });
    s.resume();
    await s.callout('#submit', 'Connection works', { side: 'left' });
    await s.wait(1200);
    await s.clearCallouts();
    await s.click('#submit', { pause: 1200 });

    // After a save, the form waits a few seconds and goes back to the guide
    // that opened it. On to the TMDB step.
    s.cut();
    await s.page.waitForURL('**/setup', { timeout: 20000 });
    await s.wait(800);
    while (!(await s.page.locator('#tmdb_key').count())) {
      await s.page.locator('.setup-actions button.primary').click();
      await s.wait(600);
    }
    s.resume();
    line = s.say('tmdb');
    await s.wait(400);
    await s.type('#tmdb_key', readFileSync(join(HERE, '.data', 'tmdb_key'), 'utf8').trim(), { delay: 12, mask: true });
    await s.wait(500);
    await s.click('button:has-text("Save and continue")', { pause: 600 });
    await line;

    // What the first run would download.
    s.cut();
    await s.page.locator('.setup-preview').waitFor({ timeout: 30000 }).catch(() => {});
    s.resume();
    line = s.say('preview');
    await s.wait(600);
    await s.callout('.setup-preview', 'Nothing downloads yet', { side: 'right' });
    await line;
    await s.clearCallouts();
    await s.click('.setup-actions button:has-text("Continue")');

    // Turn downloads on.
    line = s.say('ready', { gap: 0 });
    await s.wait(500);
    await s.hover('button:has-text("Turn downloads on")', 900);
    await line;
    await s.click('button:has-text("Turn downloads on")', { pause: 300 });

    // Home: nothing yet, and why.
    s.cut();
    await s.page.locator('.empty-text').waitFor({ timeout: 20000 });
    await s.wait(1500);
    s.resume();
    line = s.say('patience');
    await s.wait(700);
    await s.callout('.empty-text', 'Downloads run in the background', { side: 'top', pad: 12 });
    await line;
    await s.wait(800);
    await s.clearCallouts();
    await s.wait(400);
  },

  async 'part-b'(s) {
    await s.open(`${APP}/movies`);
    await resetTrailarrStorage(s);
    await preparePlex(s);
    await fixVersionCheck(s);
    await s.goto(`${APP}/movies`, 1500);
    await s.overlay('black', true);
    await s.card(sectionCard(2, 'Your library', ['Trailers next to your media', 'See what is missing', 'Download with one click']));
    await s.startRecording();
    await s.wait(SECTION_MS);
    await s.clearCard();
    await s.wait(600);
    // A poster card: its link is an empty overlay, so find it by the media id.
    const ids = {};
    for (const t of ['Dune: Part Two', 'Parasite', 'Sintel']) ids[t] = await mediaId(t);
    ids.rrr = await mediaId('RRR');
    const card = (title) => s.page.locator(`a.card-overlay[href="/media/${ids[title]}"]`);

    // The library, full of trailers.
    let line = s.say('library');
    await s.wait(400);
    await s.callout(card('Dune: Part Two'), 'Trailer downloaded', { side: 'right' });
    await s.wait(1800);
    await s.clearCallouts();
    await s.hover(card('Parasite'), 900);
    await s.scroll(420, 1400);
    await s.wait(500);
    await s.scroll(-420, 1000);
    await line;

    // A movie: the videos TMDB knows.
    await s.click(card('Dune: Part Two'), { pause: 1200 });
    line = s.say('details');
    await s.wait(300);
    await s.callout('.known-video-group-title >> nth=0', 'Trailers', { side: 'right' });
    await s.wait(1500);
    await s.clearCallouts();
    await s.hover('.known-videos-block', 600);
    await s.scroll(380, 1600);
    await s.callout('.known-video-group-title >> nth=1', 'Teasers', { side: 'right' });
    await line;
    await s.clearCallouts();
    await s.scroll(-380, 700);

    // Filters: what is still missing.
    await s.click('a[href="/movies"]', { pause: 1000 });
    line = s.say('filters');
    await s.click('button:has-text("All")', { pause: 500 });
    await s.click('[role="option"]:has-text("Missing")', { pause: 900 });
    await s.callout(card('Sintel'), 'No trailer yet', { side: 'right' });
    await line;
    await s.clearCallouts();

    // Download one with a click.
    await s.click(card('Sintel'), { pause: 1200 });
    line = s.say('download');
    await s.click('.known-video-download >> nth=0', { pause: 400 });
    await s.click('[popover]:popover-open [role="option"] >> nth=0', { pause: 800 });
    await s.callout('button:has-text("Download")', 'Downloading', { side: 'left' });
    await line;
    s.cut();
    await s.page.locator('.downloaded-icon').waitFor({ timeout: 120000 });
    await s.clearCallouts();
    s.resume();
    await s.callout('.downloaded-icon', 'Done', { side: 'right' });
    await s.wait(1500);
    await s.clearCallouts();

    // ...and Plex finds the new trailer. Sintel is a Blender open movie (CC BY).
    s.cut();
    await openPlexTrailer(s, 'Sintel');
    await s.wait(800);
    s.resume();
    line = s.say('plex');
    await s.callout('button[aria-label="Play Trailer"]', 'Trailer', { side: 'bottom', pad: 8 });
    await s.wait(900);
    await s.clearCallouts();
    await s.click('button[aria-label="Play Trailer"]', { pause: 300 });
    await line;
    // The trailer opens on dark frames; let it play into the picture.
    await s.wait(5500);

    // Profiles: movies or series.
    await section(s, 3, 'Profiles', ['For movies or for series', 'Presets and import', 'A trailer for each season'], () =>
      s.goto(`${APP}/settings/profiles`),
    );
    line = s.say('profiles');
    await s.wait(300);
    await s.callout('text=Movie Trailers', 'For movies', { side: 'bottom' });
    await s.wait(1200);
    await s.callout('text=Series Trailers', 'For series', { side: 'bottom' });
    await line;
    await s.clearCallouts();

    // Presets and import.
    line = s.say('presets');
    await s.click('button:has-text("Add New")', { pause: 600 });
    await s.click('dialog[open] button:has-text("Series")', { pause: 400 });
    await s.hover('dialog[open] select', 500);
    await s.page.locator('dialog[open] select').selectOption({ index: 2 });
    await s.callout('dialog[open] select', 'Presets', { side: 'top' });
    await s.wait(900);
    await line;
    await s.clearCallouts();
    await s.click('dialog[open] button:has-text("Cancel")', { pause: 400 });
    await s.callout('button:has-text("Import")', 'Import a profile', { side: 'bottom' });
    await s.wait(1300);
    await s.clearCallouts();

    // A trailer for each season.
    await s.click('text=Series Trailers', { pause: 1200 });
    line = s.say('seasons');
    await s.callout(s.page.locator('app-options-setting').filter({ hasText: 'Video For Each Season' }), 'One per season', { side: 'top' });
    await s.wait(1800);
    await s.clearCallouts();
    s.cut();
    await s.goto(`${APP}/media/${await mediaId('Stranger Things')}`, 1000);
    await s.page.locator('.downloads-section').scrollIntoViewIfNeeded();
    await s.wait(600);
    s.resume();
    await s.callout('.downloads-section', 'A trailer for each season', { side: 'top' });
    await s.wait(1600);
    await s.clearCallouts();
    await s.callout(s.page.locator('.downloads-section .type-badge').filter({ hasText: /^Season 1$/ }), 'Season 1', { side: 'right' });
    await line;
    await s.wait(1400);
    await s.clearCallouts();
    await s.wait(500);

    // The right trailer: original language and tags.
    await section(s, 4, 'The right trailer', ['In the original language', 'Tags choose the profile'], () =>
      s.goto(`${APP}/media/${ids.rrr ?? 0}`, 1200),
    );
    line = s.say('language');
    await s.wait(500);
    await s.hover('.downloads-section', 400);
    await s.page.locator('.downloads-section').scrollIntoViewIfNeeded();
    await s.wait(500);
    await s.callout(s.page.locator('.downloads-section :text("opus (tel)")'), 'Telugu', { side: 'right' });
    await line;
    await s.clearCallouts();
    await s.page.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
    await s.wait(800);

    // Tags.
    line = s.say('tags');
    await s.click('.tag-add', { pause: 500 });
    await s.type('input[placeholder="New tag"]', 'World cinema', { delay: 55 });
    await s.click('[popover]:popover-open button.primary:has-text("Add")', { pause: 700 });
    await s.callout('.tag-chip >> nth=0', null, { pad: 4 });
    await line;
    await s.clearCallouts();

    // ...and a profile filter that uses the tag. Shown, not saved.
    s.cut();
    await s.goto(`${APP}/settings/profiles/1`, 1000);
    await s.page.locator('button:has-text("Add/Edit Filters")').scrollIntoViewIfNeeded();
    await s.wait(500);
    s.resume();
    line = s.say('tagfilter');
    await s.click('button:has-text("Add/Edit Filters")', { pause: 700 });
    await s.click('dialog[open] button:has-text("Add Filter")', { pause: 500 });
    const row = s.page.locator('dialog[open] .filter-group').last();
    await s.hover(row.locator('select').nth(0), 500);
    await row.locator('select').nth(0).selectOption('tags');
    await s.wait(400);
    await s.hover(row.locator('select').nth(1), 400);
    await row.locator('select').nth(1).selectOption('CONTAINS');
    await s.wait(400);
    await s.hover(row.locator('select').nth(2), 400);
    await row.locator('select').nth(2).selectOption({ label: 'World cinema' });
    await s.wait(300);
    await s.callout(row, 'Only titles with this tag', { side: 'top' });
    await line;
    await s.wait(600);
    await s.clearCallouts();
    await s.click('dialog[open] button:has-text("Cancel")', { pause: 400 });

    // Stay in control: health, history, notifications.
    await section(s, 5, 'Stay in control', ['Health checks', 'A full history', 'Notifications'], () =>
      s.goto(`${APP}/settings/health`, 1000),
    );
    line = s.say('health');
    await s.hover('button:has-text("Run checks")', 700);
    await line;

    await s.click('a[href="/events"]', { pause: 1000 });
    line = s.say('history');
    await s.scroll(300, 1400);
    await line;
    await s.goto(`${APP}/settings/notifications`, 800);
    line = s.say('notify');
    await s.click('button:has-text("Add New")', { pause: 700 });
    await s.callout('input[placeholder^="e.g. discord://"]', 'Discord, Telegram, Slack…', { side: 'bottom' });
    await line;
    await s.clearCallouts();

    // Outro.
    await s.card(outroCard);
    await s.wait(500);
    await s.say('outro', { gap: 2200 });
  },
};

/** The Trailarr id of a media item, found by its title. */
async function mediaId(title) {
  const env = readFileSync(join(HERE, '.data', 'trailarr', '.env'), 'utf8');
  const key = env.match(/^API_KEY=['"]?([^'"\n]+)/m)[1];
  const media = await (await fetch(`${APP}/api/v1/media/all_raw`, { headers: { 'X-API-KEY': key } })).json();
  return media.find((m) => m.title === title).id;
}

/**
 * The demo runs a v0.15.0 build before that release exists, so the version
 * check finds v0.14.5 on GitHub and reports an update. Once v0.15.0 is out,
 * the check reports what we show here.
 */
async function fixVersionCheck(s) {
  await s.page.route('**/api/v1/health/checks**', async (route) => {
    const response = await route.fetch();
    const report = await response.json();
    for (const check of report.checks ?? []) {
      if (check.key === 'app_version') {
        check.status = 'ok';
        check.detail = check.detail.replace(' — a newer version is available.', '.');
        check.remediation = '';
      }
    }
    const bad = (report.checks ?? []).some((c) => c.status === 'warning' || c.status === 'error');
    if (!bad) report.status = 'healthy';
    await route.fulfill({ response, json: report });
  });
}

// A short test of the stage: title card, caption, cursor, callout and a cut.
parts.smoke = async (s) => {
  await s.open(`${APP}/movies`);
  await preparePlex(s);
  await openPlex(s, 'Dune: Part Two');
  await s.overlay('black', true);
  await s.card(titleCard);
  await s.startRecording();
  await s.wait(400);
  await s.say('intro', { gap: 500 });
  await s.clearCard();
  const line = s.say('problem');
  await s.hover('button:has-text("Play")', 900);
  await s.callout('button:has-text("Play")', 'No trailer', { side: 'right', pad: 10 });
  await line;
  await s.clearCallouts();
  s.cut();
  await s.wait(1500);
  s.resume();
  await s.goto(`${APP}/movies`);
  await s.say('library');
};
