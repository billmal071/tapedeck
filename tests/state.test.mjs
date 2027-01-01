import { test } from 'node:test';
import assert from 'node:assert/strict';
import { applyStatus, batchNews, clock, tabTitle, toQueue, describe, onScreen, osd, disconnectNotice, isBusy, postText, safeThumbnail, summary } from '../extension/state.js';

const rows = () => new Map([['1', { id: '1', url: 'u1', state: 'queued' }], ['2', { id: '2', url: 'u2', state: 'queued' }]]);

test('a status updates only its own row and keeps the url', () => {
  const next = applyStatus(rows(), { id: '1', state: 'failed', error: 'no' });
  assert.deepEqual(next.get('1'), { id: '1', url: 'u1', state: 'failed', error: 'no' });
  assert.equal(next.get('2').state, 'queued');
  assert.equal(applyStatus(rows(), { id: '9', state: 'saved' }).size, 2);
});
test('the card keeps the first video\'s details', () => {
  let r = applyStatus(rows(), { id: '1', state: 'downloading', info: { thumbnail: 'first' } });
  r = applyStatus(r, { id: '1', state: 'downloading', info: { thumbnail: 'second' } });
  assert.equal(r.get('1').info.thumbnail, 'first');
});
test('the helper-stopped notice names buttons that exist', () => {
  assert.doesNotMatch(disconnectNotice(true), /Download all/);
  // When nothing failed there is no Try again button, so point at the one that is always there.
  assert.doesNotMatch(disconnectNotice(true), /Try again on/);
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
  assert.match(disconnectNotice(false), /Run the Tape Deck installer, then press Download/);
});
test('a card says what happened in a few words', () => {
  assert.equal(describe({ state: 'saved', files: ['/d/a.mp4'] }), 'Saved as a.mp4');
  assert.equal(describe({ state: 'saved', files: ['/d/a #1.mp4', '/d/a #2.mp4'] }), 'Saved 2 videos: a #1.mp4, a #2.mp4');
  assert.equal(describe({ state: 'skipped', files: ['/d/a.mp4'] }), 'Already saved as a.mp4');
  assert.equal(describe({ state: 'saved', files: ['C:\\Users\\a b\\Tape Deck\\a.mp4'] }), 'Saved as a.mp4');
  assert.equal(describe({ state: 'downloading', part: 1, percent: 40.4 }), 'Downloading 40%');
  assert.equal(describe({ state: 'downloading', part: 2, percent: 10 }), 'Downloading part 2: 10%');
});
test('a length in bare seconds reads as a time', () => {
  assert.equal(clock('21'), '0:21');
  assert.equal(clock('2:10'), '2:10');
  assert.equal(clock(undefined), '');
});
test('thumbnails from YouTube are loaded', () => {
  for (const good of ['https://i.ytimg.com/vi/aqz-KE-bpKQ/maxresdefault.jpg', 'https://i.ytimg.com/vi_webp/aqz-KE-bpKQ/maxresdefault.webp']) assert.equal(safeThumbnail(good), good);
  for (const bad of ['https://i.ytimg.com.evil.io/a.jpg', 'http://i.ytimg.com/a.jpg', 'https://evil.io/i.ytimg.com/a.jpg']) assert.equal(safeThumbnail(bad), '');
});
test('thumbnails from TikTok and Instagram are loaded', () => {
  for (const good of ['https://p16-common-sign.tiktokcdn.com/a.image?x=1', 'https://p19.tiktokcdn-us.com/a', 'https://scontent-los4-1.cdninstagram.com/v/a.jpg', 'https://instagram.flos1-1.fna.fbcdn.net/a.jpg']) {
    assert.equal(safeThumbnail(good), good);
  }
  for (const bad of ['https://tiktokcdn.com.evil.io/a', 'https://evil.io/x.tiktokcdn.com/a', 'https://eviltiktokcdn.com/a', 'https://a@evil.io/.fbcdn.net/', 'http://a.fbcdn.net/a', 7]) {
    assert.equal(safeThumbnail(bad), '', String(bad));
  }
});
test('only thumbnails from known sites are loaded', () => {
  assert.equal(safeThumbnail('https://pbs.twimg.com/a.jpg'), 'https://pbs.twimg.com/a.jpg');
  for (const bad of ['https://evil.com/a.jpg', 'http://pbs.twimg.com/a.jpg', 'https://pbs.twimg.com.evil.com/a', undefined]) {
    assert.equal(safeThumbnail(bad), '');
  }
});
test('post text loses its trailing short links', () => {
  assert.equal(postText('Look at this https://t.co/abc https://t.co/def'), 'Look at this');
  assert.equal(postText(undefined), '');
});
test('the summary counts what is left and what failed', () => {
  const rows = (...s) => new Map(s.map((state, i) => [String(i), { state }]));
  assert.equal(summary(rows()), '');
  assert.equal(summary(rows('saved', 'downloading', 'queued')), '1 of 3 saved');
  assert.equal(summary(rows('saved', 'skipped', 'failed')), '2 of 3 saved, 1 failed');
});
test('the TV shows the picked tape, else the one recording, else the last saved', () => {
  const rows = (...s) => new Map(s.map((state, i) => [String(i), { id: String(i), state }]));
  assert.equal(onScreen(rows()), null);
  assert.equal(onScreen(rows('queued')), null);
  assert.equal(onScreen(rows('saved', 'downloading', 'saved')).id, '1');
  assert.equal(onScreen(rows('saved', 'skipped', 'queued')).id, '1');
  assert.equal(onScreen(rows('saved', 'downloading'), '0').id, '0');
  assert.equal(onScreen(rows('failed')).id, '0');
  assert.equal(onScreen(rows('saved'), 'gone').id, '0');
});
test('on-screen text reads like a VCR', () => {
  assert.deepEqual(osd(null), ['NO TAPE', 'paste a link']);
  assert.deepEqual(osd({ state: 'downloading', percent: 55.4 }), ['\u25cf REC', '55%']);
  assert.deepEqual(osd({ state: 'saved' }), ['\u25b6 PLAY', 'saved']);
  assert.deepEqual(osd({ state: 'skipped' }), ['\u25b6 PLAY', 'already taped']);
  assert.deepEqual(osd({ state: 'queued' }), ['\u23f8 STANDBY', 'waiting']);
  assert.deepEqual(osd({ state: 'failed' }), ['\u23cf EJECT', 'failed']);
});
const shelf = (...s) => new Map(s.map((state, i) => [String(i), { id: String(i), state }]));
test('the notification says how the batch went', () => {
  assert.equal(batchNews(shelf('saved')), '1 video saved');
  assert.equal(batchNews(shelf('saved', 'skipped', 'failed')), '2 videos saved, 1 failed');
  assert.equal(batchNews(shelf('failed', 'failed')), '2 videos failed');
});
test('the tab title counts progress only while busy', () => {
  assert.equal(tabTitle(shelf('saved', 'downloading')), '(1/2) Tape Deck');
  assert.equal(tabTitle(shelf('saved')), 'Tape Deck');
});
test('links already on their way are not queued twice', () => {
  const items = [{ id: '0' }, { id: '1' }, { id: '9' }];
  assert.deepEqual(toQueue(items, shelf('downloading', 'failed')), [{ id: '1' }, { id: '9' }]);
});
test('a second try is explained', () => {
  assert.equal(describe({ state: 'downloading', retrying: true }), "That didn't work. Trying again");
});
