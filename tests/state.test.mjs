import { test } from 'node:test';
import assert from 'node:assert/strict';
import { applyStatus, isBusy } from '../extension/state.js';

const rows = () => new Map([['1', { id: '1', url: 'u1', state: 'queued' }], ['2', { id: '2', url: 'u2', state: 'queued' }]]);

test('a status updates only its own row and keeps the url', () => {
  const next = applyStatus(rows(), { id: '1', state: 'failed', error: 'no' });
  assert.deepEqual(next.get('1'), { id: '1', url: 'u1', state: 'failed', error: 'no' });
  assert.equal(next.get('2').state, 'queued');
  assert.equal(applyStatus(rows(), { id: '9', state: 'saved' }).size, 2);
});
test('busy until every row has finished', () => {
  let r = rows();
  assert.equal(isBusy(r), true);
  r = applyStatus(r, { id: '1', state: 'saved' });
  assert.equal(isBusy(applyStatus(r, { id: '2', state: 'downloading' })), true);
  assert.equal(isBusy(applyStatus(r, { id: '2', state: 'skipped' })), false);
});
