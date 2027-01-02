// Drives the real page in headless Chrome with a real mouse, for what the other tests cannot see.
import { after, before, test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';

const CHROME = ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/usr/bin/google-chrome',
  `${process.env.ProgramFiles}\\Google\\Chrome\\Application\\chrome.exe`].find((p) => existsSync(p));
const PAGE = new URL('../extension/app.html', import.meta.url).href;
const STUB = `window.sent = []; window.host = {};
window.chrome = { storage: { local: { get: (k, cb) => setTimeout(() => cb({})), set() {} } }, notifications: { create() {} },
  permissions: { contains: async () => false, request: async () => true, remove: async () => true, onRemoved: { addListener() {} } }, cookies: { getAll: async () => [] },
  runtime: { connectNative: () => ({ onMessage: { addListener: (f) => { host.message = f; } }, onDisconnect: { addListener: (f) => { host.drop = f; } }, postMessage: (m) => sent.push(m) }) } };`;
const opts = { skip: CHROME ? false : 'needs Google Chrome' };

let chrome, socket, profile, nextId = 0;
const waiting = new Map();
const call = (method, params = {}) => new Promise((resolve, reject) => {
  waiting.set(++nextId, { resolve, reject });
  socket.send(JSON.stringify({ id: nextId, method, params }));
});
async function run(expression) {
  const { result, exceptionDetails } = await call('Runtime.evaluate', { expression: `(() => { ${expression} })()`, returnByValue: true });
  assert.equal(exceptionDetails, undefined, exceptionDetails?.exception?.description);
  return result.value;
}
const mouse = (x, y) => call('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y });

async function open({ width = 1280, reduced = false } = {}) {
  await call('Emulation.setDeviceMetricsOverride', { width, height: 900, deviceScaleFactor: 1, mobile: false });
  await call('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: reduced ? 'reduce' : 'no-preference' }] });
  await mouse(1, 1);
  await call('Page.navigate', { url: PAGE });
  const started = () => run('return document.readyState === "complete" && !!window.host?.message');
  for (let i = 0; i < 100 && !(await started()); i++) await wait(50);
  assert.ok(await started(), 'the page did not start');
  await run('sessionStorage.clear(); document.getElementById("links").value = "";');
}
const saveOne = (file = 'a.mp4') => run(`
  const links = document.getElementById('links');
  links.value = 'https://x.com/a/status/1'; links.dispatchEvent(new Event('input')); document.getElementById('go').click();
  host.message({ type: 'status', id: '1', state: 'saved', files: ['/d/${file}'] });
  links.value = 'https://x.com/a/status/2'; links.dispatchEvent(new Event('input'));`);
const box = (selector) => run(`
  const el = document.querySelector('${selector}'); el.scrollIntoView({ block: 'center' });
  const r = el.getBoundingClientRect(); return { x: r.x + r.width / 2, top: r.top, bottom: r.bottom };`);

const ended = () => chrome.signalCode ?? chrome.exitCode?.toString(); // nothing while it runs

before(async () => {
  if (!CHROME) return;
  profile = mkdtempSync(join(tmpdir(), 'tapedeck-chrome-'));
  chrome = spawn(CHROME, ['--headless=new', '--disable-gpu', '--allow-file-access-from-files', '--disable-features=MacAppCodeSignClone', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' });
  const portFile = join(profile, 'DevToolsActivePort');
  // The first start on one of GitHub's computers can take more than ten seconds.
  for (let i = 0; i < 900 && !ended() && !existsSync(portFile); i++) await wait(50);
  assert.ok(existsSync(portFile), ended() ? `Chrome stopped with ${ended()}` : 'Chrome did not start in 45 seconds');
  await wait(100);
  const port = readFileSync(portFile, 'utf8').split('\n')[0];
  const pages = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
  socket = new WebSocket(pages.find((p) => p.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve) => { socket.onopen = resolve; });
  socket.onmessage = ({ data }) => {
    const { id, result, error } = JSON.parse(data);
    if (!waiting.has(id)) return;
    const { resolve, reject } = waiting.get(id);
    waiting.delete(id);
    if (error) reject(new Error(error.message)); else resolve(result);
  };
  await call('Page.enable');
  await call('Page.addScriptToEvaluateOnNewDocument', { source: STUB });
});

after(async () => {
  socket?.close();
  if (!chrome) return;
  if (!ended()) {
    const gone = new Promise((resolve) => { chrome.once('exit', resolve); });
    chrome.kill();
    await gone;
  }
  rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
});

test('resting the mouse near a bottom edge does not make things jitter', opts, async () => {
  await open();
  await saveOne();
  await wait(500); // let the tape finish arriving
  for (const selector of ['#rows li', '#go', '#open', 'li .watch']) {
    await mouse(1, 1);
    await wait(250);
    await box(selector); // scroll first, so nothing shifts after measuring
    if (selector === 'li .watch') { // the mouse reaches it across its tape, which has risen by then
      const tape = await box('#rows li');
      await mouse(tape.x, (tape.top + tape.bottom) / 2);
      await wait(250);
    }
    const { x, bottom } = await box(selector);
    await run(`window.flips = 0; const el = document.querySelector('${selector}');
      for (const type of ['mouseenter', 'mouseleave']) el.addEventListener(type, () => { flips++; });`);
    for (let i = 0; i < 25; i++) {
      await mouse(x + (i % 2), bottom - 1.5);
      await wait(25);
    }
    assert.equal(await run('return flips'), 1, `${selector} should be entered once and stay hovered`);
  }
});

const places = `return JSON.stringify([...document.querySelectorAll('#rows li, .tape, #go, #open, .watch, .knob, .thumb img, #cookies')].map((el) => {
  const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
  return [el.id || el.classList[0] || el.tagName, ...[r.x, r.y + scrollY, r.width, r.height].map(Math.round), s.rotate, s.scale, getComputedStyle(el, '::after').bottom, getComputedStyle(el, '::after').scale];
}));`;

for (const [name, setup] of [
  ['the system asks for reduced motion', { reduced: true }],
  ['screen effects are switched off', { calm: true }],
  ['effects are switched on but the system asks for reduced motion', { reduced: true, calm: true }], // starts off, so the click switches them on
]) {
  test(`nothing moves on hover or press when ${name}`, opts, async () => {
    await open(setup);
    if (setup.calm) await run('document.getElementById("effects").click();');
    await saveOne();
    await run('document.querySelector(".thumb img").hidden = false;');
    await mouse(1, 1);
    await wait(100);
    const still = await run(places);
    for (const selector of ['#rows li', '#go', '#open', 'li .watch', '.knob', '.thumb', '.login']) {
      const { x, top, bottom } = await box(selector);
      await mouse(x, (top + bottom) / 2);
      await wait(60);
      assert.equal(await run(places), still, `hovering ${selector}`);
    }
    for (const selector of ['#open', '.login', 'li .watch']) {
      const { x, top, bottom } = await box(selector);
      const press = { x, y: (top + bottom) / 2, button: 'left', clickCount: 1 };
      await call('Input.dispatchMouseEvent', { type: 'mousePressed', ...press });
      assert.equal(await run(places), still, `pressing ${selector}`);
      await call('Input.dispatchMouseEvent', { type: 'mouseReleased', ...press });
      await run('document.querySelector(".thumb img").hidden = false;'); // redrawing hides it, as this tape has no picture
      assert.equal(await run(places), still, `after pressing ${selector}`);
    }
    const knob = 'return getComputedStyle(document.getElementById("cookies"), "::after").left';
    await wait(200); // settled after the press above
    const atOnce = await run(`document.getElementById("cookies").click(); ${knob}`);
    await wait(200);
    assert.equal(atOnce, await run(knob), 'the switch jumps, it does not slide');
  });
}

test('resting the mouse at the rim of a knob does not make it flicker', opts, async () => {
  await open();
  const { x, top, bottom } = await box('.knob + .knob');
  await run('window.turns = 0; document.querySelector(".knob + .knob").addEventListener("transitionrun", () => { turns++; });');
  let most = 0;
  for (const gap of [0, 0.2, 0.4, 0.6]) { // the flicker lived in a band this narrow, just outside the 20px radius
    await mouse(1, 1);
    await wait(300);
    await run('turns = 0;');
    for (let i = 0; i < 14; i++) { await mouse(x + (i % 2) / 10, (top + bottom) / 2 + 20 + gap); await wait(22); }
    most = Math.max(most, await run('return turns'));
  }
  assert.ok(most <= 1, `turned ${most} times`);
});

test('with effects on, a tape rises but its shelf stays put', opts, async () => {
  await open();
  await saveOne();
  await mouse(1, 1);
  await wait(500);
  const where = () => run(`const li = document.querySelector('#rows li'); const shelf = parseFloat(getComputedStyle(li, '::after').bottom);
    return { tape: document.querySelector('.tape').getBoundingClientRect().top + scrollY, shelf: li.getBoundingClientRect().bottom + scrollY - shelf };`);
  const { x, top, bottom } = await box('#rows li');
  const rest = await where();
  await mouse(x, (top + bottom) / 2);
  await wait(300);
  const lifted = await where();
  assert.ok(lifted.tape < rest.tape - 4);
  assert.equal(lifted.shelf, rest.shelf);
});

test('a very narrow window with a name box does not scroll sideways', opts, async () => {
  await open({ width: 320 });
  await saveOne();
  assert.equal(await run('return document.querySelectorAll("#names input").length'), 1);
  assert.ok((await run('return document.documentElement.scrollWidth')) <= 320);
});

test('pressing Watch brings the TV into view', opts, async () => {
  await open({ width: 600 });
  await saveOne();
  await box('li .watch');
  await run('document.querySelector("li .watch").click();');
  const { top, bottom } = await run('const r = document.querySelector(".screen").getBoundingClientRect(); return { top: r.top, bottom: r.bottom };');
  assert.ok(top >= -1 && bottom <= 901, `screen at ${top}..${bottom}`);
});

test('a silent video in the best quality plays to its end after a click on Watch', opts, async () => {
  await open({ reduced: true });
  await saveOne('a.webm');
  const { x, top, bottom } = await box('li .watch');
  const press = { x, y: (top + bottom) / 2, button: 'left', clickCount: 1 };
  await call('Input.dispatchMouseEvent', { type: 'mousePressed', ...press });
  await call('Input.dispatchMouseEvent', { type: 'mouseReleased', ...press });
  const video = readFileSync(new URL('silent.webm', import.meta.url));
  const asked = await run(`const { type, name, token } = sent.at(-1);
    host.message({ type: 'chunk', token, data: '${video.toString('base64')}', size: ${video.length}, last: true }); return [type, name];`);
  assert.deepEqual(asked, ['read', 'a.webm']);
  const state = () => run('const v = document.getElementById("tv-video"); return { over: v.ended, error: v.error?.message, width: v.videoWidth, shown: !v.hidden };');
  for (let i = 0; i < 600 && !(await state()).over && !(await state()).error; i++) await wait(50);
  assert.deepEqual(await state(), { over: true, width: 64, shown: true });
});
