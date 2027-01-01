import { parseLinks } from './links.js';
import { applyStatus, describe, disconnectNotice, isBusy } from './state.js';

const HOST = 'dev.godofshinobi.xvs';
const SETUP = disconnectNotice(false);
const $ = (id) => document.getElementById(id);
let rows = new Map();
let port = null;
let setupProblem = '';

function render() {
  $('rows').replaceChildren(...[...rows.values()].map((r) => {
    const li = document.createElement('li');
    li.className = r.state;
    li.textContent = r.url;
    const note = document.createElement('small');
    note.textContent = describe(r);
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

$('go').addEventListener('click', () => {
  const items = parseLinks($('links').value);
  if (!items.length) {
    $('notice').textContent = 'No X post links found. A link looks like https://x.com/name/status/123';
    return;
  }
  $('notice').textContent = setupProblem;
  rows = new Map(items.map((i) => [i.id, { ...i, state: 'queued' }]));
  render();
  if (!port) connect();
  port?.postMessage({ type: 'download', items, useCookies: $('cookies').checked });
});

$('cookies').addEventListener('change', () => chrome.storage.local.set({ useCookies: $('cookies').checked }));
chrome.storage.local.get('useCookies', (s) => { $('cookies').checked = s.useCookies === true; });
addEventListener('beforeunload', (e) => { if (isBusy(rows)) e.preventDefault(); });
connect();
