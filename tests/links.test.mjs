import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseLinks } from '../extension/links.js';

test('normalises and dedupes messy input', () => {
  const t = 'look https://twitter.com/ab/status/12?s=20\nhttps://mobile.twitter.com/ab/status/12/video/1 and https://x.com/i/status/34.';
  assert.deepEqual(parseLinks(t), [
    { id: '12', url: 'https://x.com/ab/status/12' },
    { id: '34', url: 'https://x.com/i/status/34' },
  ]);
});
test('ignores anything that is not a post on x or twitter', () => {
  assert.deepEqual(parseLinks('https://x.com/ab https://evilx.com/a/status/1 https://x.com.evil.io/a/status/1'), []);
});
