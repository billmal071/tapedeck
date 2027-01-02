import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loginDomains, notAVideo, otherLinks, parseLinks, whose } from '../extension/links.js';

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
  assert.equal(otherLinks('https://x.com/a/status/1 https://vimeo.com/1 https://x.com/a and words'), 2);
  assert.equal(otherLinks('https://x.com/a/status/1.'), 0);
});
test('reads TikTok links, short ones included', () => {
  const t = 'https://www.tiktok.com/@some.one_1/video/6984138651336838402?is_from_webapp=1 https://vm.tiktok.com/ZMabc123/ https://vt.tiktok.com/ZSxyz/ https://www.tiktok.com/t/ZTabc9/ https://m.tiktok.com/@b/video/77';
  assert.deepEqual(parseLinks(t), [
    { id: 'tiktok:6984138651336838402', url: 'https://www.tiktok.com/@some.one_1/video/6984138651336838402' },
    { id: 'tiktok:ZMabc123', url: 'https://vm.tiktok.com/ZMabc123' },
    { id: 'tiktok:ZSxyz', url: 'https://vt.tiktok.com/ZSxyz' },
    { id: 'tiktok:ZTabc9', url: 'https://www.tiktok.com/t/ZTabc9' },
    { id: 'tiktok:77', url: 'https://www.tiktok.com/@b/video/77' },
  ]);
});
test('reads Instagram posts and reels', () => {
  const t = 'https://www.instagram.com/reel/CDUMkliABpa/?igsh=abc== https://instagram.com/p/BQ0eAlwhDrw https://www.instagram.com/some.one/reel/Ch-_8/ https://www.instagram.com/reels/Abc/ https://www.instagram.com/tv/Def/ https://www.instagram.com/p/CDUMkliABpa/';
  assert.deepEqual(parseLinks(t), [
    { id: 'instagram:CDUMkliABpa', url: 'https://www.instagram.com/reel/CDUMkliABpa' },
    { id: 'instagram:BQ0eAlwhDrw', url: 'https://www.instagram.com/p/BQ0eAlwhDrw' },
    { id: 'instagram:Ch-_8', url: 'https://www.instagram.com/reel/Ch-_8' },
    { id: 'instagram:Abc', url: 'https://www.instagram.com/reel/Abc' },
    { id: 'instagram:Def', url: 'https://www.instagram.com/tv/Def' },
  ]);
});
test('reads every form of a YouTube link', () => {
  for (const link of ['https://www.youtube.com/watch?v=aqz-KE-bpKQ', 'https://youtube.com/watch?app=desktop&v=aqz-KE-bpKQ&t=10s', 'https://m.youtube.com/watch?v=aqz-KE-bpKQ&list=PL1&index=2',
    'https://youtu.be/aqz-KE-bpKQ?si=abc_123', 'https://www.youtube.com/shorts/aqz-KE-bpKQ?feature=share', 'https://www.youtube.com/live/aqz-KE-bpKQ', 'https://music.youtube.com/watch?v=aqz-KE-bpKQ',
    'https://www.youtube.com/embed/aqz-KE-bpKQ', 'https://www.youtube-nocookie.com/embed/aqz-KE-bpKQ?rel=0', 'HTTPS://YouTu.be/aqz-KE-bpKQ.',
    'https://www.youtube.com/e/aqz-KE-bpKQ', 'https://www.youtube.com/watch/aqz-KE-bpKQ', 'https://www.youtube.com/watch/?v=aqz-KE-bpKQ', 'https://www.youtube.com/?v=aqz-KE-bpKQ',
    'https://youtube.com/?app=desktop&v=aqz-KE-bpKQ', 'https://youtu.be/watch?v=aqz-KE-bpKQ', 'https://www.youtube.com/watch?app=desktop&amp;v=aqz-KE-bpKQ&amp;t=10s']) {
    assert.deepEqual(parseLinks(`look ${link} nice`), [{ id: 'youtube:aqz-KE-bpKQ', url: 'https://www.youtube.com/watch?v=aqz-KE-bpKQ' }], link);
  }
});
test('reads TikTok short links and Instagram links pasted with nothing between them', () => {
  const ids = (text) => parseLinks(text).map(({ id }) => id);
  assert.deepEqual(ids('https://vt.tiktok.com/ZSabc123/https://vm.tiktok.com/ZMdef456https://www.tiktok.com/t/ZTghi789https://x.com/a/status/1'),
    ['tiktok:ZSabc123', 'tiktok:ZMdef456', 'tiktok:ZTghi789', '1']);
  assert.deepEqual(ids('https://www.instagram.com/reel/C_a-b1https://www.instagram.com/p/Dhttp9http://instagram.com/tv/E2'),
    ['instagram:C_a-b1', 'instagram:Dhttp9', 'instagram:E2']);
});

test('reads YouTube links pasted with nothing between them', () => {
  const t = 'https://youtu.be/aqz-KE-bpKQhttps://www.youtube.com/watch?v=YE7VzlLtp-4http://youtu.be/jNQXAC9IVRwHTTPS://vimeo.com/1';
  assert.deepEqual(parseLinks(t).map((l) => l.id), ['youtube:aqz-KE-bpKQ', 'youtube:YE7VzlLtp-4', 'youtube:jNQXAC9IVRw']);
  for (const link of ['https://youtu.be/aqz-KE-bpKQhttp', 'https://youtu.be/aqz-KE-bpKQhttps:', 'https://youtu.be/aqz-KE-bpKQshttps://']) assert.deepEqual(parseLinks(link), [], link);
});
test('ignores YouTube links that are not one video', () => {
  const t = ['https://www.youtube.com/@Blender', 'https://www.youtube.com/playlist?list=PLabcdefghijk', 'https://www.youtube.com/channel/UCSMOQeBJ2RAnuFungnQOxLg', 'https://www.youtube.com/watch?list=PL1',
    'https://www.youtube.com/watch?v=short', 'https://www.youtube.com/watch?v=aqz-KE-bpKQtoolong', 'https://youtu.be/aqz-KE-bpKQtoolong', 'https://www.youtube.com/results?search_query=v=aqz-KE-bpKQ',
    'https://youtube.com.evil.io/watch?v=aqz-KE-bpKQ', 'https://evilyoutube.com/watch?v=aqz-KE-bpKQ', 'https://evil.io/youtu.be/aqz-KE-bpKQ', 'https://www.youtube.com/watch?xv=aqz-KE-bpKQ',
    'https://www.youtube.com/?xv=aqz-KE-bpKQ', 'https://www.youtube.com/?list=PL1&xv=aqz-KE-bpKQ', 'https://www.youtube.com/watch?v=aqz-KE-bpKQtoolong&t=1', 'https://www.youtube.com/e/aqz-KE-bpKQtoolong',
    'https://www.youtube.com/embed/videoseries?list=PL1', 'https://www.youtube.com/embed/live_stream?channel=UCSMOQeBJ2RAnuFungnQOxLg', 'https://www.youtube.com/watch?v=videoseries', 'https://youtu.be/live_stream'];
  assert.deepEqual(parseLinks(t.join(' ')), []);
  assert.equal(otherLinks(t.join(' ')), t.length);
});
test('keeps links from different sites in the order they were pasted', () => {
  const t = 'https://www.instagram.com/p/Aa https://x.com/a/status/7 https://www.tiktok.com/@a/video/7';
  assert.deepEqual(parseLinks(t).map((l) => l.id), ['instagram:Aa', '7', 'tiktok:7']);
  assert.equal(otherLinks(t), 0);
});
test('ignores profiles, music, stories and lookalike sites', () => {
  const t = ['https://www.tiktok.com/@a', 'https://www.tiktok.com/music/x-1', 'https://www.tiktok.com/@a/photo/12', 'https://www.instagram.com/someone/',
    'https://www.instagram.com/reels/audio/123/', 'https://www.instagram.com/stories/a/12/', 'https://www.instagram.com/share/reel/Abc',
    'https://eviltiktok.com/@a/video/1', 'https://www.tiktok.com.evil.io/@a/video/1', 'https://instagram.com.evil.io/p/A', 'https://evil.io/instagram.com/p/A'];
  assert.deepEqual(parseLinks(t.join(' ')), []);
  assert.equal(otherLinks(t.join(' ')), t.length);
});
test('says whose post a link is, as far as the link tells', () => {
  const who = (link) => whose(parseLinks(link)[0].url);
  assert.equal(who('https://x.com/ab/status/1'), '@ab');
  assert.equal(who('https://x.com/i/status/1'), 'X post');
  assert.equal(who('https://www.tiktok.com/@some.one/video/1'), '@some.one');
  assert.equal(who('https://vm.tiktok.com/ZMabc'), 'TikTok video');
  assert.equal(who('https://www.tiktok.com/t/ZMabc'), 'TikTok video');
  assert.equal(who('https://www.instagram.com/reel/A'), 'Instagram reel');
  assert.equal(who('https://www.instagram.com/p/A'), 'Instagram post');
  assert.equal(who('https://youtu.be/aqz-KE-bpKQ'), 'YouTube video');
});
test('reads the other addresses TikTok uses for a video', () => {
  for (const link of ['https://m.tiktok.com/v/77.html?x=1', 'https://www.tiktok.com/embed/v2/77', 'https://www.tiktok.com/embed/77']) {
    assert.deepEqual(parseLinks(link), [{ id: 'tiktok:77', url: 'https://www.tiktok.com/@/video/77' }], link);
  }
});
test('reads the TikTok links that leave out the name', () => {
  assert.deepEqual(parseLinks('https://www.tiktok.com/@/video/77'), [{ id: 'tiktok:77', url: 'https://www.tiktok.com/@/video/77' }]);
  assert.equal(whose('https://www.tiktok.com/@/video/77'), 'TikTok video');
});
test('tells a wrong kind of link from a site that is not supported', () => {
  for (const link of ['https://www.instagram.com/share/reel/Abc', 'https://www.tiktok.com/@a/photo/12', 'https://x.com/someone', 'https://instagram.com', 'https://www.youtube.com/@Blender', 'https://youtu.be/',
    'https://www.youtube.com/embed/videoseries?list=PL1', 'https://www.youtube-nocookie.com/embed/videoseries?list=PL1', 'https://www.youtube.com/embed/live_stream?channel=UC1']) {
    assert.equal(notAVideo(`https://x.com/a/status/1 ${link}`), true, link);
  }
  for (const link of ['https://vimeo.com/1', 'https://notyoutube.com/@a', 'https://youtube-nocookie.com.evil.io/embed/a', 'https://www.youtube-kids.com/a', 'https://evilx.com/a', 'https://tiktok.com.evil.io/@a', 'https://x.com/a/status/1', 'no links']) {
    assert.equal(notAVideo(link), false, link);
  }
});
test('is quick with long text that is made to be slow', () => {
  const text = ['https://youtube.com/?', 'https://youtube.com/watch?', '&', '&amp;', '&amp;v=', '?v=', 'https://youtube.com/', 'https://youtu.be/watch?a&', 'https://youtu.be/aqz-KE-bpKQ', 'https://youtube-nocookie.', 'a.', '-'];
  for (const start of ['', 'https://youtube.com/watch?', 'https://youtube.com/?', 'https://youtu.be/', 'https://']) {
    for (const part of text) {
      const long = (start + part.repeat(100_000)).slice(0, 100_000), before = performance.now();
      parseLinks(long); notAVideo(long); otherLinks(long);
      const took = performance.now() - before;
      assert.ok(took < 300, `${start} ${part} took ${Math.round(took)} ms`);
    }
  }
});
test('knows which login each link needs', () => {
  const need = (...urls) => loginDomains(urls.map((url) => ({ url })));
  assert.deepEqual(need('https://x.com/a/status/1', 'https://x.com/b/status/2'), ['x.com', 'twitter.com']);
  assert.deepEqual(need('https://vm.tiktok.com/Z', 'https://www.instagram.com/p/A', 'https://www.tiktok.com/@a/video/1'), ['tiktok.com', 'instagram.com']);
  assert.deepEqual(need('https://www.youtube.com/watch?v=aqz-KE-bpKQ'), []);
});
