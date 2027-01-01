import { test } from 'node:test';
import assert from 'node:assert/strict';
import { otherLinks, parseLinks } from '../extension/links.js';

test('normalises and dedupes messy input', () => {
  const t = 'look https://twitter.com/ab/status/12?s=20\nhttps://mobile.twitter.com/ab/status/12/video/1 and https://x.com/i/status/34.';
  assert.deepEqual(parseLinks(t), [
    { id: '12', url: 'https://x.com/ab/status/12' },
    { id: '34', url: 'https://x.com/i/status/34' },
  ]);
});
test('accepts the other forms of a post link', () => {
  const t = 'https://x.com/i/web/status/5 https://m.twitter.com/ab/statuses/6';
  assert.deepEqual(parseLinks(t), [
    { id: '5', url: 'https://x.com/i/status/5' },
    { id: '6', url: 'https://x.com/ab/status/6' },
  ]);
});
test('ignores anything that is not a post on x or twitter', () => {
  assert.deepEqual(parseLinks('https://x.com/ab https://evilx.com/a/status/1 https://x.com.evil.io/a/status/1'), []);
});
test('counts links that are not X posts', () => {
  assert.equal(otherLinks('https://x.com/a/status/1 https://youtu.be/q https://x.com/a and words'), 2);
  assert.equal(otherLinks('https://x.com/a/status/1.'), 0);
});
