import { parseLinks } from './links.js';
import { applyStatus, clock, describe, onScreen, osd, disconnectNotice, isBusy, postText, safeThumbnail, summary } from './state.js';

const HOST = 'dev.godofshinobi.xvs';
const SETUP = disconnectNotice(false);
const $ = (id) => document.getElementById(id);
let rows = new Map();
let port = null;
let setupProblem = '';

const cards = new Map();
let picked = null;

function renderTV() {
  const row = onScreen(rows, picked);
  const [mode, value] = osd(row);
  const info = row?.info ?? {};
  $('osd-mode').textContent = mode;
  $('osd-value').textContent = value;
  $('osd-title').textContent = info.uploader ? `${info.uploader}: ${postText(info.description)}` : '';
  const picture = safeThumbnail(info.thumbnail);
  if (picture && $('tv-picture').getAttribute('src') !== picture) $('tv-picture').src = picture;
  $('tv-picture').hidden = !picture;
  $('tv-picture').parentElement.classList.toggle('failed', row?.state === 'failed');

  const all = [...rows.values()];
  const done = all.filter((r) => r.state === 'saved' || r.state === 'skipped').length;
  $('count').textContent = `${String(done).padStart(2, '0')}:${String(all.length).padStart(2, '0')}`;
}

// Snow on the screen while there is no picture.
function snow() {
  const context = $('static').getContext('2d');
  const frame = context.createImageData(160, 90);
  for (let i = 0; i < frame.data.length; i += 4) {
    frame.data.fill(Math.random() * 200, i, i + 3);
    frame.data[i + 3] = 255;
  }
  context.putImageData(frame, 0, 0);
}
snow();
if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
  setInterval(() => { if ($('tv-picture').hidden) snow(); }, 80);
}

function makeCard(row) {
  const el = document.createElement('li');
  el.innerHTML = `<button class="thumb" title="Show on the TV"><img alt="" hidden><span class="sticker" aria-hidden="true"></span><span class="length"></span></button>
    <div class="label"><a class="who" target="_blank" rel="noreferrer"></a><p class="text"></p></div>
    <div class="window" aria-hidden="true"><i class="reel left"></i><i class="reel right"></i></div>
    <p class="note"></p><button class="retry">Try again</button>`;
  el.querySelector('.thumb').addEventListener('click', () => { picked = row.id; render(); });
  el.querySelector('.retry').addEventListener('click', () => {
    const { id, url } = rows.get(row.id);
    rows.set(id, { id, url, state: 'queued' });
    render();
    download([{ id, url }]);
  });
  return el;
}

// Cards are updated in place so thumbnails do not reload on every progress tick.
function render() {
  for (const [id, el] of cards) {
    if (!rows.has(id)) { el.remove(); cards.delete(id); }
  }
  for (const r of rows.values()) {
    if (!cards.has(r.id)) {
      cards.set(r.id, makeCard(r));
      $('rows').append(cards.get(r.id));
    }
    const el = cards.get(r.id);
    const find = (selector) => el.querySelector(selector);
    const info = r.info ?? {};
    const handle = info.uploader_id ?? new URL(r.url).pathname.split('/')[1];
    el.className = r.state;
    el.classList.toggle('picked', r.id === picked);
    const thumbnail = safeThumbnail(info.thumbnail);
    if (thumbnail && find('img').getAttribute('src') !== thumbnail) find('img').src = thumbnail;
    find('img').hidden = !thumbnail;
    const done = r.state === 'saved' || r.state === 'skipped';
    el.style.setProperty('--p', done ? 1 : (r.percent ?? 0) / 100);
    find('.sticker').textContent = { downloading: 'recording', saved: 'saved', skipped: 'already taped', failed: 'no luck' }[r.state] ?? '';
    find('.length').textContent = clock(info.duration_string);
    find('.who').textContent = info.uploader ?? (handle === 'i' ? 'X post' : `@${handle}`);
    find('.who').href = r.url;
    find('.text').textContent = postText(info.description);
    find('.note').textContent = describe(r);
    find('.retry').hidden = r.state !== 'failed';
  }
  renderTV();
  $('summary').textContent = summary(rows);
  $('empty').hidden = rows.size > 0;
  updateButton();
}

function updateButton() {
  const n = parseLinks($('links').value).length;
  const busy = isBusy(rows);
  $('go').disabled = busy || !n;
  $('go').textContent = busy ? 'Downloading' : n > 1 ? `Download ${n} videos` : n ? 'Download video' : 'Download';
}

function download(items) {
  if (!port) connect();
  port?.postMessage({ type: 'download', items, useCookies: $('cookies').checked });
}

function connect() {
  port = chrome.runtime.connectNative(HOST);
  let ready = false;
  port.onMessage.addListener((msg) => {
    if (msg.type === 'ready') {
      ready = true;
      setupProblem = msg.ytdlp && msg.ffmpeg ? '' : SETUP;
      $('notice').textContent = setupProblem;
    } else {
      rows = applyStatus(rows, msg);
      render();
    }
  });
  port.onDisconnect.addListener(() => {
    void chrome.runtime.lastError;
    port = null;
    $('notice').textContent = disconnectNotice(ready);
    for (const r of rows.values()) {
      if (r.state === 'queued' || r.state === 'downloading') {
        rows = applyStatus(rows, { id: r.id, state: 'failed', error: 'The helper stopped' });
      }
    }
    render();
  });
  port.postMessage({ type: 'ping' });
}

$('links').addEventListener('input', () => {
  const text = $('links').value.trim();
  $('notice').textContent = text && !parseLinks(text).length
    ? 'No X post links found. A link looks like https://x.com/name/status/123'
    : setupProblem;
  updateButton();
});

$('go').addEventListener('click', () => {
  const items = parseLinks($('links').value);
  $('notice').textContent = setupProblem;
  rows = new Map(items.map((i) => [i.id, { ...i, state: 'queued' }]));
  cards.clear();
  picked = null;
  $('rows').replaceChildren();
  render();
  download(items);
});

$('cookies').addEventListener('change', () => chrome.storage.local.set({ useCookies: $('cookies').checked }));
chrome.storage.local.get('useCookies', (s) => { $('cookies').checked = s.useCookies === true; });
renderTV();
addEventListener('beforeunload', (e) => { if (isBusy(rows)) e.preventDefault(); });
connect();
