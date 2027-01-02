import { loginDomains, notAVideo, otherLinks, parseLinks, whose } from './links.js';
import { HELPER_VERSION, MISSING_TOOLS, OUTDATED, applyStatus, batchNews, clock, describe, disconnectNotice, fileName, fileType, isBusy, onScreen, osd, postText, safeThumbnail, summary, tabTitle, toQueue } from './state.js';

const HOST = 'dev.godofshinobi.tapedeck';
const SETUP = disconnectNotice(false);
// Chrome grants this when the login is switched on, and it is given back when switched off.
const LOGIN = {
  permissions: ['cookies'],
  // Chrome goes by http for the few cookies not marked Secure. They are only ever used over https.
  origins: ['*://*.x.com/*', '*://*.twitter.com/*', '*://*.tiktok.com/*', '*://*.instagram.com/*'],
};
// Kept for this tab, so a reload does not lose links that are typed or still downloading.
function keepDraft() {
  const unfinished = [...rows.values()].filter((r) => r.state === 'queued' || r.state === 'downloading').map((r) => r.url);
  sessionStorage.setItem('draft', [...unfinished, $('links').value].filter(Boolean).join('\n'));
}
const $ = (id) => document.getElementById(id);
const cards = new Map();
const batch = new Map(); // id -> row, for everything asked for since the queue was last empty
let rows = new Map();
let port = null;
const notices = { setup: '', login: '', links: '' }; // what the page has to say, each until it is settled
function note(changes) {
  Object.assign(notices, changes);
  const text = Object.values(notices).filter(Boolean).join(' ');
  if ($('notice').textContent !== text) $('notice').textContent = text; // a screen reader reads it out each time it is set
}
let picked = null;
let names = JSON.parse(sessionStorage.getItem('names') ?? '{}'); // post id -> chosen file name
let playing = null; // { id, files, from, index, token, url }, plus pieces and percent while loading
let token = 0;
let calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

const nameOf = (r) => r.info?.uploader ?? whose(r.url);
// For screen readers: numbered when several tapes share a name.
function spokenName(r) {
  const same = [...rows.values()].filter((other) => nameOf(other) === nameOf(r));
  return same.length > 1 ? `${nameOf(r)} ${same.findIndex((other) => other.id === r.id) + 1}` : nameOf(r);
}

const gone = new Set(); // pictures that failed to load: some sites' links to them expire
const pictureOf = (info) => (gone.has(info?.thumbnail) ? '' : safeThumbnail(info?.thumbnail));

function nameBox(id) {
  const label = document.createElement('label');
  label.dataset.id = id;
  const input = document.createElement('input');
  Object.assign(input, { value: names[id] ?? '', placeholder: 'optional', maxLength: 100 });
  input.addEventListener('input', () => { names[id] = input.value; sessionStorage.setItem('names', JSON.stringify(names)); });
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') submit(); });
  label.append(document.createElement('span'), input);
  return label;
}

// One optional name box per link waiting to be downloaded.
function renderNames() {
  const items = toQueue(parseLinks($('links').value), rows);
  const wanted = new Set(items.map((i) => i.id));
  const old = new Map([...$('names').children].map((el) => [el.dataset.id, el]));
  for (const [id, el] of old) if (!wanted.has(id)) el.remove();
  items.forEach(({ id, url }, i) => {
    const label = old.get(id) ?? nameBox(id);
    // Numbered, because two links can be from the same account.
    const text = `Name ${i + 1}, ${whose(url)}`;
    if (label.firstChild.textContent !== text) label.firstChild.textContent = text;
    // Moving a box would drop the cursor, so leave the ones already in place.
    const here = $('names').children[i] ?? null;
    if (here !== label) $('names').insertBefore(label, here);
  });
}

function stopPlaying() {
  if (document.activeElement === $('tv-video')) cards.get(playing?.id)?.querySelector('.watch').focus({ preventScroll: true });
  if (playing?.pieces) port?.postMessage({ type: 'stop' });
  if (playing?.url) URL.revokeObjectURL(playing.url);
  playing = null;
  $('tv-video').removeAttribute('src');
  $('tv-video').load();
  $('tv-video').hidden = true;
}

function load(index) {
  Object.assign(playing, { index, token: ++token, pieces: [], percent: 0 });
  if (!port) connect();
  port?.postMessage({ type: 'read', name: fileName(playing.files[index]), token });
  const which = playing.files.length > 1 ? `, video ${index + 1} of ${playing.files.length}` : '';
  $('announce').textContent = `Loading ${spokenName(rows.get(playing.id))}${which}`;
  renderTV();
}

function watch(id) {
  if (notices.setup === OUTDATED) { // it would not understand the request
    $('notice').textContent = OUTDATED;
    return;
  }
  stopPlaying();
  picked = id;
  playing = { id, files: rows.get(id).files, from: document.activeElement };
  load(0);
  render();
  document.querySelector('.screen').scrollIntoView({ block: 'nearest' });
}

function receive(piece) {
  if (!playing?.pieces || piece.token !== playing.token) return;
  const bytes = Uint8Array.from(atob(piece.data), (c) => c.charCodeAt(0));
  playing.pieces.push(new Blob([bytes])); // a blob can live outside this page's memory
  playing.received = (playing.pieces.length > 1 ? playing.received : 0) + bytes.length;
  playing.percent = Math.round((100 * playing.received) / (piece.size || 1));
  if (!piece.last) return renderTV();
  if (playing.url) URL.revokeObjectURL(playing.url);
  playing.url = URL.createObjectURL(new Blob(playing.pieces, { type: fileType(playing.files[playing.index]) }));
  playing.pieces = null;
  $('tv-video').src = playing.url;
  $('tv-video').hidden = false;
  $('tv-video').play()?.catch(() => {}); // the controls are there if autoplay is refused
  // Only follow on from the button that asked; by now the person may be typing elsewhere.
  if (document.activeElement === playing.from) $('tv-video').focus();
  renderTV();
}

function renderTV() {
  const row = onScreen(rows, picked);
  const [mode, value] = playing?.pieces ? ['◌ LOADING', `${playing.percent}%`] : osd(row);
  const info = row?.info ?? {};
  $('osd-mode').textContent = mode;
  $('osd-value').textContent = value;
  $('osd-title').textContent = info.uploader ? `${info.uploader}: ${postText(info.description)}` : '';
  const picture = pictureOf(info);
  if (picture && $('tv-picture').getAttribute('src') !== picture) $('tv-picture').src = picture;
  $('tv-picture').hidden = !picture;
  const screen = document.querySelector('.screen').classList;
  screen.toggle('failed', row?.state === 'failed');
  screen.toggle('loading', !!playing?.pieces);

  const all = [...rows.values()];
  const done = all.filter((r) => r.state === 'saved' || r.state === 'skipped').length;
  $('count').textContent = `${String(done).padStart(2, '0')}:${String(all.length).padStart(2, '0')}`;
}

function snow() {
  const context = $('static').getContext('2d');
  const frame = context.createImageData(160, 90);
  for (let i = 0; i < frame.data.length; i += 4) {
    frame.data.fill(Math.random() * 200, i, i + 3);
    frame.data[i + 3] = 255;
  }
  context.putImageData(frame, 0, 0);
}

function showEffects() {
  document.documentElement.classList.toggle('calm', calm);
  $('effects').setAttribute('aria-pressed', String(!calm));
  $('effects').textContent = calm ? 'Screen effects off' : 'Screen effects on';
}

function makeCard(id) {
  const el = document.createElement('li');
  el.innerHTML = `<div class="tape"><button class="thumb"><img alt="" hidden><span class="sticker" aria-hidden="true"></span><span class="length"></span></button>
    <div class="label"><a class="who" target="_blank" rel="noreferrer"></a><p class="text"></p></div>
    <div class="window" role="progressbar" aria-valuemin="0" aria-valuemax="100"><i class="reel left"></i><i class="reel right"></i></div>
    <p class="note"></p><button class="watch">▶ Watch</button><button class="retry">Try again</button></div>`;
  el.querySelector('.thumb').addEventListener('click', () => {
    if (rows.get(id).files?.length) return watch(id);
    stopPlaying();
    picked = id;
    render();
  });
  el.querySelector('.watch').addEventListener('click', () => watch(id));
  el.querySelector('img').addEventListener('error', () => {
    gone.add(rows.get(id)?.info?.thumbnail);
    render();
  });
  el.querySelector('.retry').addEventListener('click', () => {
    el.querySelector('.thumb').focus(); // the button is about to disappear
    const { url } = rows.get(id);
    start([{ id, url, name: names[id] }]);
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
      cards.set(r.id, makeCard(r.id));
      $('rows').append(cards.get(r.id));
    }
    const el = cards.get(r.id);
    const find = (selector) => el.querySelector(selector);
    const info = r.info ?? {};
    const name = nameOf(r);
    const spoken = spokenName(r);
    const done = r.state === 'saved' || r.state === 'skipped';
    const progress = done ? 100 : Math.round(r.percent ?? 0);
    el.className = r.state;
    el.classList.toggle('picked', r.id === picked);
    el.style.setProperty('--p', progress / 100);
    const thumbnail = pictureOf(info);
    if (thumbnail && find('img').getAttribute('src') !== thumbnail) find('img').src = thumbnail;
    find('img').hidden = !thumbnail;
    find('.thumb').setAttribute('aria-label', `${done ? 'Watch' : 'Show'} ${spoken} on the TV`);
    find('.thumb').setAttribute('aria-pressed', String(r.id === picked));
    find('.sticker').textContent = { downloading: 'recording', saved: 'saved', skipped: 'already taped', failed: 'no luck' }[r.state] ?? '';
    find('.length').textContent = clock(info.duration_string);
    find('.who').textContent = name;
    find('.who').href = r.url;
    find('.who').setAttribute('aria-label', spoken);
    find('.text').textContent = postText(info.description);
    find('.window').setAttribute('aria-label', `${spoken} download`);
    find('.window').setAttribute('aria-valuenow', progress);
    find('.note').textContent = describe(r);
    find('.retry').hidden = r.state !== 'failed';
    find('.watch').hidden = !(done && r.files?.length);
    find('.watch').setAttribute('aria-label', `Watch ${spoken} on the TV`);
    find('.retry').setAttribute('aria-label', `Try ${spoken} again`);
  }
  renderTV();
  $('summary').textContent = summary(rows);
  $('empty').hidden = rows.size > 0;
  $('clear').hidden = ![...rows.values()].some((r) => ['saved', 'skipped', 'failed'].includes(r.state));
  document.title = tabTitle(rows);
  updateButton();
  finishBatch();
  keepDraft();
}

function finishBatch() {
  if (!batch.size || isBusy(rows)) return;
  const finished = new Map(batch);
  batch.clear();
  chrome.notifications.create({ type: 'basic', iconUrl: 'icons/icon128.png', title: 'Tape Deck', message: batchNews(finished) });
}

function updateButton() {
  renderNames();
  const n = toQueue(parseLinks($('links').value), rows).length;
  const verb = isBusy(rows) ? 'Add' : 'Download';
  $('go').disabled = !n;
  $('go').textContent = n > 1 ? `${verb} ${n} videos` : n ? `${verb} video` : isBusy(rows) ? 'Recording' : 'Download';
}

function showLogin(on) {
  $('cookies').checked = on;
  chrome.storage.local.set({ useCookies: on });
}

// Chrome can stop sharing the login without us: in its settings, or from another tab.
function loginTaken() {
  showLogin(false);
  chrome.permissions.remove(LOGIN).catch(() => {}); // what is left of it
  note({ login: 'Chrome no longer shares your login, so it is switched off.' });
}

async function readLogin(items) {
  // Asked every time, because for a site taken back Chrome gives no cookies and no error.
  if (!await chrome.permissions.contains(LOGIN)) throw new Error('not allowed');
  return (await Promise.all(loginDomains(items).map((domain) => chrome.cookies.getAll({ domain })))).flat();
}

function start(items) {
  if (!playing || playing.over) backToQueue(); // a new download does not interrupt what is on
  for (const { id, url } of items) {
    rows.set(id, { id, url, state: 'queued' });
    if (playing?.id === id) stopPlaying();
    batch.set(id, rows.get(id));
  }
  render();
  if (!port) connect();
  const best = $('best').checked;
  if (!$('cookies').checked) return port?.postMessage({ type: 'download', items, best });
  readLogin(items).catch(() => { if ($('cookies').checked) loginTaken(); })
    .then((cookies) => port?.postMessage({ type: 'download', items, best, cookies }));
}

const WRONG_KIND = "Channels, playlists, profiles, stories and photos can't be saved. For an Instagram share link, open it and copy the address it leads to.";
function skippedNote(text) {
  const n = otherLinks(text);
  if (!n) return '';
  return `${n} link${n > 1 ? 's' : ''} skipped. ${notAVideo(text) ? WRONG_KIND : 'Only links from YouTube, X, TikTok and Instagram work.'}`;
}

function linksNote() {
  const text = $('links').value.trim();
  if (!text || parseLinks(text).length) return skippedNote(text);
  return notAVideo(text) ? `That link is not a video post. ${WRONG_KIND}` : 'No video links found. Copy the link of a video on YouTube, X, TikTok or Instagram.';
}

function backToQueue() {
  stopPlaying();
  picked = null;
}

function submit() {
  const items = toQueue(parseLinks($('links').value), rows);
  if (!items.length) return;
  note({ login: '', links: skippedNote($('links').value) });
  $('links').value = '';
  $('links').focus({ preventScroll: true }); // the button or name box just used is going away
  start(items.map((i) => ({ ...i, name: names[i.id]?.trim() || undefined })));
  updateButton();
}

function connect() {
  port = chrome.runtime.connectNative(HOST);
  let ready = false;
  port.onMessage.addListener((msg) => {
    if (msg.type === 'ready') {
      ready = true;
      note({ setup: msg.version !== HELPER_VERSION ? OUTDATED : msg.ytdlp && msg.ffmpeg ? '' : MISSING_TOOLS });
      return;
    }
    if (msg.type === 'chunk') return receive(msg);
    if (msg.type === 'notice') {
      if (msg.token !== undefined) { // about a tape, which may no longer be the one wanted
        if (msg.token !== playing?.token) return;
        playing.pieces = null;
        stopPlaying();
        renderTV();
      }
      $('notice').textContent = msg.error;
      return;
    }
    rows = applyStatus(rows, msg);
    if (batch.has(msg.id) && rows.has(msg.id)) batch.set(msg.id, rows.get(msg.id));
    if (msg.state === 'failed' && rows.has(msg.id)) $('announce').textContent = `${spokenName(rows.get(msg.id))}: ${msg.error}`;
    render();
  });
  port.onDisconnect.addListener(() => {
    void chrome.runtime.lastError;
    port = null;
    if (playing?.pieces) stopPlaying();
    if (!ready) notices.setup = SETUP;
    $('notice').textContent = [disconnectNotice(ready), notices.login].filter(Boolean).join(' ');
    const unfinished = [...rows.values()].filter((r) => r.state === 'queued' || r.state === 'downloading');
    for (const r of unfinished) {
      rows = applyStatus(rows, { id: r.id, state: 'failed', error: 'The helper stopped' });
      batch.set(r.id, rows.get(r.id));
    }
    // Hand the links back so nothing has to be copied again.
    const typed = $('links').value.trim();
    const queued = new Set(parseLinks(typed).map((l) => l.id));
    const back = unfinished.filter((r) => !queued.has(r.id)).map((r) => r.url);
    if (back.length) $('links').value = [typed, ...back].filter(Boolean).join('\n');
    notices.links = linksNote();
    render();
  });
  port.postMessage({ type: 'ping' });
}

$('links').addEventListener('input', () => {
  note({ links: linksNote() });
  keepDraft();
  updateButton();
});
$('links').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); submit(); }
});
$('go').addEventListener('click', submit);
$('open').addEventListener('click', () => {
  if (!port) connect();
  port?.postMessage({ type: 'open' });
});
$('clear').addEventListener('click', () => {
  rows = new Map([...rows].filter(([, r]) => r.state === 'queued' || r.state === 'downloading'));
  picked = null;
  if (playing && !rows.has(playing.id)) stopPlaying();
  render();
  $('links').focus();
});
$('effects').addEventListener('click', () => {
  calm = !calm;
  chrome.storage.local.set({ calm });
  showEffects();
});
// A post with several videos plays them one after another.
$('tv-video').addEventListener('ended', () => {
  if (!playing) return;
  if (playing.index + 1 < playing.files.length) return load(playing.index + 1);
  playing.over = true; // it can be replayed until there is something newer to show
  if (isBusy(rows)) { backToQueue(); render(); }
});
$('tv-video').addEventListener('play', () => { if (playing) playing.over = false; });
$('best').addEventListener('change', () => chrome.storage.local.set({ best: $('best').checked }));
$('cookies').addEventListener('change', async () => {
  if (!$('cookies').checked) {
    chrome.permissions.remove(LOGIN).catch(() => {});
    note({ login: '' });
    return showLogin(false);
  }
  note({ login: '' }); // so that a second no is read out too
  const allowed = await chrome.permissions.request(LOGIN).catch(() => false);
  showLogin(allowed);
  note({ login: allowed ? '' : 'Chrome did not get permission to share your login, so it stays off.' });
});
chrome.permissions.onRemoved.addListener(async () => {
  if ($('cookies').checked && !await chrome.permissions.contains(LOGIN) && $('cookies').checked) loginTaken();
});
chrome.storage.local.get(['useCookies', 'best', 'calm'], (s) => {
  $('best').checked = s.best === true;
  if (s.useCookies) chrome.permissions.contains(LOGIN).then((allowed) => (allowed ? showLogin(true) : loginTaken()));
  calm = s.calm ?? calm;
  showEffects();
});
snow();
setInterval(() => { if (!calm && $('tv-picture').hidden) snow(); }, 80);
$('links').value = sessionStorage.getItem('draft') ?? '';
showEffects();
render();
addEventListener('beforeunload', (e) => { if (isBusy(rows)) e.preventDefault(); });
connect();
