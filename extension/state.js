export function applyStatus(rows, { id, type, ...change }) {
  const next = new Map(rows);
  const row = next.get(id);
  // A post with several videos reports each one; the card keeps the first.
  if (row) {
    const { retrying, ...kept } = row;
    next.set(id, { ...kept, ...change, ...(row.info && { info: row.info }) });
  }
  return next;
}

export const isBusy = (rows) => [...rows.values()].some((r) => r.state === 'queued' || r.state === 'downloading');

export const disconnectNotice = (wasReady) =>
  wasReady
    ? 'The helper stopped. Press Download to try again.'
    : 'The helper is not set up. Run the Tape Deck installer, then press Download.';

export const fileName = (path) => path.split(/[\\/]/).pop();

export const fileType = (path) => ({ webm: 'video/webm', m4a: 'audio/mp4' })[path.split('.').pop()] ?? 'video/mp4';

export function describe({ state, percent = 0, part = 1, files = [], error, retrying }) {
  if (state === 'queued') return 'Waiting';
  if (state === 'downloading' && retrying) return "That didn't work. Trying again";
  if (state === 'downloading') return `Downloading ${part > 1 ? `part ${part}: ` : ''}${Math.round(percent)}%`;
  if (state === 'failed') return error;
  const label = state === 'skipped' ? 'Already saved' : 'Saved';
  const names = files.map(fileName).join(', ');
  return files.length > 1 ? `${label} ${files.length} videos: ${names}` : `${label} as ${names}`;
}

const PICTURES = /^https:\/\/(?:pbs\.twimg\.com|i\.ytimg\.com|[\w.-]+\.(?:tiktokcdn(?:-us|-eu)?\.com|cdninstagram\.com|fbcdn\.net))\//;
export const safeThumbnail = (url) => (typeof url === 'string' && PICTURES.test(url) ? url : '');

export const postText = (text = '') => text.replace(/(\s*https:\/\/t\.co\/\w+)+\s*$/, '').trim();

export function summary(rows) {
  if (!rows.size) return '';
  const all = [...rows.values()];
  const saved = all.filter((r) => r.state === 'saved' || r.state === 'skipped').length;
  const failed = all.filter((r) => r.state === 'failed').length;
  return `${saved} of ${all.length} saved${failed ? `, ${failed} failed` : ''}`;
}

// yt-dlp gives videos under a minute as bare seconds.
export const clock = (length = '') => (/^\d+$/.test(length) ? `0:${length.padStart(2, '0')}` : length);

export function onScreen(rows, picked) {
  if (rows.has(picked)) return rows.get(picked);
  const all = [...rows.values()];
  return all.find((r) => r.state === 'downloading')
    ?? all.findLast((r) => r.state === 'saved' || r.state === 'skipped')
    ?? all.findLast((r) => r.state === 'failed')
    ?? null;
}

export function osd(row) {
  if (!row) return ['NO TAPE', 'paste a link'];
  return {
    queued: ['⏸ STANDBY', 'waiting'],
    downloading: ['● REC', `${Math.round(row.percent ?? 0)}%`],
    saved: ['▶ PLAY', 'saved'],
    skipped: ['▶ PLAY', 'already taped'],
    failed: ['⏏ EJECT', 'failed'],
  }[row.state];
}

const count = (rows, ...states) => [...rows.values()].filter((r) => states.includes(r.state)).length;
const videos = (n) => `${n} video${n === 1 ? '' : 's'}`;

export function batchNews(rows) {
  const saved = count(rows, 'saved', 'skipped');
  const failed = count(rows, 'failed');
  if (!saved) return `${videos(failed)} failed`;
  return `${videos(saved)} saved${failed ? `, ${failed} failed` : ''}`;
}

export const tabTitle = (rows) =>
  `${isBusy(rows) ? `(${rows.size - count(rows, 'queued', 'downloading')}/${rows.size}) ` : ''}Tape Deck`;

export const toQueue = (items, rows) =>
  items.filter((i) => !['queued', 'downloading'].includes(rows.get(i.id)?.state));

// Bump with VERSION in helper/tapedeck.py: the installed helper is a copy that can fall behind.
export const HELPER_VERSION = 13;
export const OUTDATED = 'The helper is out of date. Run the Tape Deck installer again, then reload this page.';
export const MISSING_TOOLS = 'yt-dlp or ffmpeg is missing. Run the Tape Deck installer again, then reload this page.';
