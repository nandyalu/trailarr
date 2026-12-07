// The stage: a Chromium window in a virtual X display, recorded by ffmpeg,
// with an overlay for the cursor, captions, callouts and title cards.
//
// Times in the timeline are in seconds from the "reveal": the moment the
// black start screen goes away. render.py finds that moment in the video
// with ffmpeg's blackdetect filter, so audio and video line up.

import { spawn } from 'node:child_process';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const HERE = dirname(dirname(fileURLToPath(import.meta.url)));
const OVERLAY = readFileSync(join(HERE, 'lib', 'overlay.js'), 'utf8');
const DISPLAY = ':99';
const SIZE = { w: 1920, h: 1080 };
const SCALE = 4 / 3; // CSS viewport 1440x810, drawn at 1920x1080
const FPS = 60;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

export class Stage {
  constructor({ out, narration, durations }) {
    this.out = out;
    this.narration = narration;
    this.durations = durations;
    this.timeline = [];
    this.cursor = { x: 720, y: 405 };
    this.captionText = null;
    this.cardHtml = null;
    this.t0 = null;
  }

  now() {
    return (Date.now() - this.t0) / 1000;
  }

  log(type, data = {}) {
    this.timeline.push({ type, t: this.t0 ? this.now() : 0, ...data });
  }

  // ---- lifecycle -------------------------------------------------------

  async open(url) {
    mkdirSync(dirname(this.out), { recursive: true });
    this.xvfb = spawn('Xvfb', [DISPLAY, '-screen', '0', `${SIZE.w}x${SIZE.h}x24`, '-nolisten', 'tcp'], {
      stdio: 'ignore',
    });
    await sleep(800);
    this.context = await chromium.launchPersistentContext(join(HERE, '.data', 'chrome-profile'), {
      headless: false,
      viewport: null,
      colorScheme: 'dark',
      env: { ...process.env, DISPLAY },
      args: [
        '--kiosk',
        // Chromium reads the window size in scaled (CSS) pixels.
        `--window-size=${Math.round(SIZE.w / SCALE)},${Math.round(SIZE.h / SCALE)}`,
        '--window-position=0,0',
        `--force-device-scale-factor=${SCALE}`,
        '--hide-scrollbars',
        '--disable-infobars',
        '--no-first-run',
        '--disable-features=Translate,MediaRouter',
        '--autoplay-policy=no-user-gesture-required',
      ],
    });
    await this.context.addInitScript(OVERLAY);
    this.page = this.context.pages()[0] ?? (await this.context.newPage());
    await this.page.goto(url, { waitUntil: 'networkidle' });
    await this.overlay('black', true);
    await this.overlay('cursorTo', this.cursor.x, this.cursor.y);
    await sleep(500);
  }

  async startRecording() {
    this.ffmpeg = spawn(
      'ffmpeg',
      ['-y', '-v', 'error', '-f', 'x11grab', '-draw_mouse', '0', '-framerate', String(FPS),
        '-video_size', `${SIZE.w}x${SIZE.h}`, '-i', `${DISPLAY}.0`,
        '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '0', '-pix_fmt', 'yuv444p', this.out],
      { stdio: ['pipe', 'inherit', 'inherit'] },
    );
    await sleep(1500); // black frames for blackdetect
    await this.overlay('black', false);
    this.t0 = Date.now();
    this.log('reveal');
  }

  async close() {
    await sleep(300);
    this.log('end');
    if (this.ffmpeg) {
      this.ffmpeg.stdin.write('q');
      await new Promise((r) => this.ffmpeg.on('close', r));
    }
    writeFileSync(this.out.replace(/\.mkv$/, '.timeline.json'), JSON.stringify(this.timeline, null, 2));
    await this.context.close();
    this.xvfb.kill();
  }

  // ---- overlay ---------------------------------------------------------

  async overlay(fn, ...args) {
    // The overlay script runs in every document; wait for it after a navigation.
    await this.page.waitForFunction(() => !!window.__sc, null, { timeout: 15000 });
    return this.page.evaluate(([f, a]) => window.__sc[f](...a), [fn, args]);
  }

  /** Navigate with a full page load, then restore the cursor and caption. */
  async goto(url, settle = 800) {
    await this.page.goto(url, { waitUntil: 'networkidle' }).catch(() => {});
    await this.overlay('cursorTo', this.cursor.x, this.cursor.y);
    if (this.captionText) await this.overlay('caption', this.captionText);
    // A card stays up across a page load: navigate under it inside a cut.
    if (this.cardHtml) await this.overlay('card', this.cardHtml);
    await sleep(settle);
    // A page can mount its overlay late; place the cursor again.
    await this.overlay('cursorTo', this.cursor.x, this.cursor.y);
  }

  // ---- narration -------------------------------------------------------

  /** Start a narration line. Resolves when the line ends (plus a short gap). */
  say(id, { gap = 350 } = {}) {
    const text = this.narration[id];
    const secs = this.durations[id];
    if (text === undefined || secs === undefined) throw new Error(`No narration line '${id}'.`);
    this.log('say', { id });
    this.captionText = text;
    const shown = this.overlay('caption', text);
    return shown.then(() => sleep(secs * 1000 + gap)).then(async () => {
      if (this.captionText === text) {
        this.captionText = null;
        await this.overlay('caption', null);
      }
    });
  }

  // ---- cuts ------------------------------------------------------------

  /** Everything between cut() and resume() is removed from the final video. */
  cut() {
    this.log('cut');
  }

  resume() {
    this.log('resume');
  }

  // ---- pointer and keyboard -------------------------------------------

  async moveTo(x, y, ms) {
    const from = { ...this.cursor };
    const dist = Math.hypot(x - from.x, y - from.y);
    const total = ms ?? Math.min(1100, 350 + dist * 0.7);
    const steps = Math.max(1, Math.round(total / (1000 / FPS)));
    for (let i = 1; i <= steps; i++) {
      const k = ease(i / steps);
      const px = from.x + (x - from.x) * k;
      const py = from.y + (y - from.y) * k;
      await this.page.mouse.move(px, py);
      await this.overlay('cursorTo', px, py);
      await sleep(1000 / FPS);
    }
    this.cursor = { x, y };
  }

  async box(target) {
    const loc = typeof target === 'string' ? this.page.locator(target).first() : target;
    await loc.waitFor({ state: 'visible', timeout: 15000 });
    await loc.scrollIntoViewIfNeeded();
    return loc.boundingBox();
  }

  async hover(target, ms) {
    const b = await this.box(target);
    await this.moveTo(b.x + b.width / 2, b.y + b.height / 2, ms);
    return b;
  }

  async click(target, { pause = 250 } = {}) {
    await this.hover(target);
    await sleep(120);
    await this.overlay('ripple', this.cursor.x, this.cursor.y);
    await this.page.mouse.down();
    await sleep(70);
    await this.page.mouse.up();
    await sleep(pause);
  }

  async type(target, text, { delay = 45, mask = false } = {}) {
    await this.click(target);
    const loc = typeof target === 'string' ? this.page.locator(target).first() : target;
    if (mask) await loc.evaluate((el) => (el.style.webkitTextSecurity = 'disc'));
    await loc.fill('');
    await this.page.keyboard.type(text, { delay });
  }

  /** Scroll the page (or the element under the cursor) smoothly. */
  async scroll(dy, ms = 900) {
    const steps = Math.round(ms / (1000 / FPS));
    let done = 0;
    for (let i = 1; i <= steps; i++) {
      const target = Math.round(dy * ease(i / steps));
      await this.page.mouse.wheel(0, target - done);
      done = target;
      await sleep(1000 / FPS);
    }
  }

  // ---- annotations -----------------------------------------------------

  /** Draw a ring around an element with a label beside it. */
  async callout(target, text, { side = 'right', pad = 6 } = {}) {
    const b = await this.box(target);
    await this.overlay('callout', { x: b.x - pad, y: b.y - pad, w: b.width + pad * 2, h: b.height + pad * 2, text, side });
  }

  async clearCallouts() {
    await this.overlay('clearCallouts');
  }

  async card(html, { ms } = {}) {
    this.cardHtml = html;
    await this.overlay('card', html);
    if (ms) await sleep(ms);
  }

  async clearCard() {
    this.cardHtml = null;
    await this.overlay('card', null);
  }

  wait(ms) {
    return sleep(ms);
  }
}
