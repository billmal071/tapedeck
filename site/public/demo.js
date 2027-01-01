// Stands in for Chrome and the helper, so the real app can be tried on the website. Nothing is downloaded from any other site.
(() => {
  const TAPES = {
    1: { clip: 'waves', file: 'Six in the morning', uploader: 'demo_pier', description: 'Six in the morning and nobody else is here' },
    'tiktok:2': { clip: 'noodles', file: 'First bowl of the day', uploader: 'demo.noodles', description: 'First bowl of the day' },
    'instagram:CAT': { clip: 'cat', file: 'Cat meets pigeon', uploader: 'demo.roofcat', description: 'He has been watching this pigeon for an hour' },
  };
  sessionStorage.setItem('names', '{}');
  sessionStorage.setItem('draft', 'https://x.com/demo_pier/status/1\nhttps://www.tiktok.com/@demo.noodles/video/2\nhttps://www.instagram.com/reel/CAT');

  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  let tell = () => {};
  let reading = null;
  let line = Promise.resolve();

  async function record({ id, name }) {
    const say = (state, more) => tell({ type: 'status', id, state, ...more });
    const tape = TAPES[id];
    if (!tape) {
      await wait(500);
      return say('failed', { error: 'This is only a demo. Install Tape Deck to save this one.' });
    }
    const { uploader, description } = tape;
    say('downloading', { percent: 0, info: { uploader, description, duration_string: '6', thumbnail: `../clips/${tape.clip}.png` } });
    for (let percent = 0; percent < 100; percent += 4 + Math.random() * 7) {
      say('downloading', { percent });
      await wait(110);
    }
    say('saved', { files: [`/Tape Deck/${name || tape.file}.mp4`] });
    tape.saved = `${name || tape.file}.mp4`;
  }

  async function play({ name, token }) {
    reading = token;
    const tape = Object.values(TAPES).find((t) => t.saved === name);
    const data = new Uint8Array(await (await fetch(`../clips/${tape.clip}.mp4`)).arrayBuffer());
    for (let at = 0; at < data.length && reading === token; at += 9000) {
      const piece = data.subarray(at, at + 9000);
      tell({ type: 'chunk', token, size: data.length, data: btoa(String.fromCharCode(...piece)), last: at + 9000 >= data.length });
      await wait(60);
    }
  }

  const helper = {
    async ping() { tell({ type: 'ready', version: (await import('./state.js')).HELPER_VERSION, ytdlp: true, ffmpeg: true }); },
    download({ items }) {
      for (const item of items) {
        tell({ type: 'status', id: item.id, state: 'queued' });
        line = line.then(() => record(item));
      }
    },
    read: play,
    stop() { reading = null; },
    open() { tell({ type: 'notice', error: 'Once installed, this opens your videos folder.' }); },
  };

  // The real app asks before closing while it records. Here there is nothing to lose.
  addEventListener('beforeunload', (event) => event.stopImmediatePropagation());

  const stored = {};
  let shared = false;
  window.chrome = {
    runtime: {
      connectNative: () => ({
        onMessage: { addListener: (listener) => { tell = listener; } },
        onDisconnect: { addListener() {} },
        postMessage: (message) => setTimeout(() => helper[message.type]?.(message)),
      }),
    },
    storage: { local: { get: (keys, done) => setTimeout(() => done(stored)), set: (more) => Object.assign(stored, more) } },
    permissions: {
      contains: async () => shared,
      request: async () => { shared = true; return true; },
      remove: async () => { shared = false; return true; },
      onRemoved: { addListener() {} },
    },
    cookies: { getAll: async () => [] },
    notifications: { create() {} },
  };
})();
