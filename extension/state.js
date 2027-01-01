export function applyStatus(rows, { id, type, ...change }) {
  const next = new Map(rows);
  if (next.has(id)) next.set(id, { ...next.get(id), ...change });
  return next;
}

export const isBusy = (rows) => [...rows.values()].some((r) => r.state === 'queued' || r.state === 'downloading');

export const disconnectNotice = (wasReady) =>
  wasReady
    ? 'The helper stopped. Press Download all to try again.'
    : 'The helper is not set up. Run helper/install.sh, then reload this page.';

export function describe({ state, percent = 0, part = 1, files = [], error }) {
  if (state === 'queued') return 'Waiting';
  if (state === 'downloading') return `Downloading ${part > 1 ? `part ${part}: ` : ''}${Math.round(percent)}%`;
  if (state === 'failed') return error;
  const label = state === 'skipped' ? 'Already saved' : 'Saved';
  return `${label}${files.length > 1 ? ` ${files.length} videos` : ''}: ${files.join(', ')}`;
}
