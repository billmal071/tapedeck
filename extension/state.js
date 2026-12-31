export function applyStatus(rows, { id, type, ...change }) {
  const next = new Map(rows);
  if (next.has(id)) next.set(id, { ...next.get(id), ...change });
  return next;
}

export const isBusy = (rows) => [...rows.values()].some((r) => r.state === 'queued' || r.state === 'downloading');
