import { test } from 'node:test';
import assert from 'node:assert/strict';
import { applyStatus, describe, disconnectNotice, isBusy } from '../extension/state.js';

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
test('a helper that stops is not reported as missing', () => {
  assert.match(disconnectNotice(true), /stopped/);
  assert.match(disconnectNotice(false), /install\.sh/);
});
test('a row names every saved video and the part being downloaded', () => {
  assert.equal(describe({ state: 'saved', files: ['/d/a.mp4'] }), 'Saved: /d/a.mp4');
  assert.equal(describe({ state: 'saved', files: ['/d/a #1.mp4', '/d/a #2.mp4'] }), 'Saved 2 videos: /d/a #1.mp4, /d/a #2.mp4');
  assert.equal(describe({ state: 'skipped', files: ['/d/a.mp4'] }), 'Already saved: /d/a.mp4');
  assert.equal(describe({ state: 'downloading', part: 1, percent: 40.4 }), 'Downloading 40%');
  assert.equal(describe({ state: 'downloading', part: 2, percent: 10 }), 'Downloading part 2: 10%');
});
