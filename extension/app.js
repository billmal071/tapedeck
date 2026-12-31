import { parseLinks } from './links.js';
import { applyStatus, isBusy } from './state.js';

const HOST = 'dev.godofshinobi.xvs';
const SETUP = 'The helper is not set up. Run helper/install.sh, then reload this page.';
const $ = (id) => document.getElementById(id);
let rows = new Map();
let port = null;

function render() {
  $('rows').replaceChildren(...[...rows.values()].map((r) => {
    const li = document.createElement('li');
    li.className = r.state;
    li.textContent = r.url;
    const note = document.createElement('small');
    note.textContent = {
      queued: 'Waiting',
      downloading: `Downloading ${Math.round(r.percent ?? 0)}%`,
      saved: `Saved: ${r.file}`,
      skipped: `Already saved: ${r.file}`,
      failed: r.error,
    }[r.state];
    li.append(note);
    if (r.state === 'downloading') {
      const bar = document.createElement('progress');
      Object.assign(bar, { max: 100, value: r.percent ?? 0 });
      li.append(bar);
    }
    return li;
  }));
  $('go').disabled = isBusy(rows);
}

function connect() {
  port = chrome.runtime.connectNative(HOST);
  port.onMessage.addListener((msg) => {
    if (msg.type === 'ready') {
      $('notice').textContent = msg.ytdlp && msg.ffmpeg ? '' : SETUP;
    } else {
      rows = applyStatus(rows, msg);
      render();
    }
  });
  port.onDisconnect.addListener(() => {
    void chrome.runtime.lastError;
    port = null;
    $('notice').textContent = SETUP;
    for (const r of rows.values()) {
      if (r.state === 'queued' || r.state === 'downloading') {
        rows = applyStatus(rows, { id: r.id, state: 'failed', error: 'The helper stopped' });
      }
    }
    render();
  });
  port.postMessage({ type: 'ping' });
}

$('go').addEventListener('click', () => {
  const items = parseLinks($('links').value);
  if (!items.length) {
    $('notice').textContent = 'No X post links found. A link looks like https://x.com/name/status/123';
    return;
  }
  $('notice').textContent = '';
  rows = new Map(items.map((i) => [i.id, { ...i, state: 'queued' }]));
  render();
  if (!port) connect();
  port?.postMessage({ type: 'download', items, useCookies: $('cookies').checked });
});

$('cookies').addEventListener('change', () => chrome.storage.local.set({ useCookies: $('cookies').checked }));
chrome.storage.local.get('useCookies', (s) => { $('cookies').checked = s.useCookies === true; });
addEventListener('beforeunload', (e) => { if (isBusy(rows)) e.preventDefault(); });
connect();
