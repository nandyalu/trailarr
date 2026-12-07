// Injected into every page by Playwright (addInitScript). Draws the fake
// cursor, captions, callouts and title cards in a shadow root, so the page
// styles do not touch them and they do not touch the page.
(() => {
  if (window.top !== window) return;

  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; }
    .layer { position: fixed; inset: 0; pointer-events: none; z-index: 2147483647;
      font-family: Inter, Roboto, system-ui, sans-serif; }
    .cursor { position: fixed; left: 0; top: 0; width: 26px; height: 26px; will-change: transform;
      filter: drop-shadow(0 2px 3px rgb(0 0 0 / 55%)); z-index: 4; }
    .ripple { position: fixed; width: 44px; height: 44px; margin: -22px 0 0 -22px; border-radius: 50%;
      border: 3px solid rgb(255 255 255 / 90%); animation: ripple 520ms ease-out forwards; z-index: 4; }
    @keyframes ripple { from { transform: scale(0.3); opacity: 1; } to { transform: scale(1.4); opacity: 0; } }

    .caption { position: fixed; left: 50%; bottom: 38px; transform: translate(-50%, 12px);
      max-width: 1040px; padding: 14px 26px; border-radius: 14px; opacity: 0;
      background: rgb(8 12 14 / 82%); color: #fff; font-size: 25px; line-height: 1.35;
      font-weight: 500; text-align: center; letter-spacing: 0.005em;
      box-shadow: 0 10px 30px rgb(0 0 0 / 40%); backdrop-filter: blur(6px);
      transition: opacity 260ms ease, transform 260ms ease; z-index: 7; }
    .caption.on { opacity: 1; transform: translate(-50%, 0); }

    .ring { position: fixed; border-radius: 12px; border: 3px solid #ffb22e;
      box-shadow: 0 0 0 4px rgb(255 178 46 / 25%), 0 0 24px rgb(255 178 46 / 45%);
      animation: pop 380ms cubic-bezier(.2,1.4,.4,1) both; z-index: 2; }
    .label { position: fixed; padding: 8px 14px; border-radius: 10px; white-space: nowrap;
      background: #ffb22e; color: #1b1300; font-size: 19px; font-weight: 700;
      box-shadow: 0 6px 18px rgb(0 0 0 / 45%); animation: pop 380ms 120ms cubic-bezier(.2,1.4,.4,1) both; z-index: 2; }
    @keyframes pop { from { transform: scale(0.85); opacity: 0; } to { transform: scale(1); opacity: 1; } }

    .card { position: fixed; inset: 0; display: grid; place-items: center; opacity: 0;
      background: radial-gradient(1200px 700px at 50% 40%, #1d3a3a 0%, #0d1616 55%, #070b0b 100%);
      color: #e9f3f2; transition: opacity 450ms ease; z-index: 5; text-align: center; }
    .card.on { opacity: 1; }
    .card img { height: 120px; }
    .card h1 { font-size: 54px; font-weight: 800; margin: 28px 0 10px; letter-spacing: -0.01em; }
    .card p { font-size: 26px; margin: 8px 0; color: #b9cfcd; }
    .card .links { margin-top: 34px; display: grid; gap: 10px; font-size: 24px; color: #e9f3f2; }
    .card .links b { color: #6fd6c9; font-weight: 600; }
    .card .kicker { font-size: 18px; letter-spacing: 0.22em; text-transform: uppercase;
      color: #6fd6c9; font-weight: 700; margin: 0; }
    .card .kicker + h1 { margin-top: 14px; }
    .card ul { list-style: none; padding: 0; margin: 34px auto 0; display: grid; gap: 16px;
      font-size: 30px; text-align: left; width: max-content; }
    .card li { opacity: 0; animation: rise 520ms cubic-bezier(.2,.8,.3,1) forwards; }
    .card li:nth-child(1) { animation-delay: 350ms; }
    .card li:nth-child(2) { animation-delay: 650ms; }
    .card li:nth-child(3) { animation-delay: 950ms; }
    .card li::before { content: ''; display: inline-block; width: 11px; height: 11px; border-radius: 50%;
      background: #ffb22e; margin-right: 20px; vertical-align: middle; }
    .card .love { margin-top: 44px; font-size: 20px; color: #8fa9a7; }
    .card .love span { color: #ff5a6a; }
    @keyframes rise { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: none; } }

    .black { position: fixed; inset: 0; background: #000; z-index: 8; display: none; }
    .black.on { display: block; }
  `;

  const CURSOR = `<svg class="cursor" viewBox="0 0 26 26" xmlns="http://www.w3.org/2000/svg">
    <path d="M4 2 L4 21 L9 16.5 L12.5 24 L15.8 22.6 L12.4 15.2 L19 15.2 Z"
      fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>`;

  let root, cursor, caption, card, black, callouts = [];

  function mount() {
    if (root) return;
    const host = document.createElement('div');
    host.id = '__showcase';
    root = host.attachShadow({ mode: 'open' });
    root.innerHTML = `<style>${CSS}</style><div class="layer">${CURSOR}
      <div class="caption"></div><div class="card"></div><div class="black"></div></div>`;
    cursor = root.querySelector('.cursor');
    caption = root.querySelector('.caption');
    card = root.querySelector('.card');
    black = root.querySelector('.black');
    document.documentElement.appendChild(host);
  }

  function ready(fn) {
    return (...args) => { mount(); return fn(...args); };
  }

  window.__sc = {
    cursorTo: ready((x, y) => { cursor.style.transform = `translate(${x - 4}px, ${y - 2}px)`; }),
    ripple: ready((x, y) => {
      const r = document.createElement('div');
      r.className = 'ripple';
      r.style.left = `${x}px`;
      r.style.top = `${y}px`;
      root.querySelector('.layer').appendChild(r);
      setTimeout(() => r.remove(), 600);
    }),
    caption: ready((text) => {
      if (text) { caption.textContent = text; caption.classList.add('on'); }
      else caption.classList.remove('on');
    }),
    callout: ready(({ x, y, w, h, text, side }) => {
      const layer = root.querySelector('.layer');
      const ring = document.createElement('div');
      ring.className = 'ring';
      Object.assign(ring.style, { left: `${x}px`, top: `${y}px`, width: `${w}px`, height: `${h}px` });
      layer.appendChild(ring);
      callouts.push(ring);
      if (!text) return;
      const label = document.createElement('div');
      label.className = 'label';
      label.textContent = text;
      layer.appendChild(label);
      const lw = label.offsetWidth, lh = label.offsetHeight, gap = 14;
      const pos = {
        right: [x + w + gap, y + h / 2 - lh / 2],
        left: [x - lw - gap, y + h / 2 - lh / 2],
        top: [x + w / 2 - lw / 2, y - lh - gap],
        bottom: [x + w / 2 - lw / 2, y + h + gap],
      }[side];
      const maxX = window.innerWidth - lw - 8, maxY = window.innerHeight - lh - 8;
      label.style.left = `${Math.max(8, Math.min(maxX, pos[0]))}px`;
      label.style.top = `${Math.max(8, Math.min(maxY, pos[1]))}px`;
      callouts.push(label);
    }),
    clearCallouts: ready(() => { callouts.forEach((c) => c.remove()); callouts = []; }),
    card: ready((html) => {
      if (html) { card.innerHTML = html; card.classList.add('on'); }
      else card.classList.remove('on');
    }),
    black: ready((on) => black.classList.toggle('on', on)),
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
