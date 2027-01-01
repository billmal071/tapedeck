// Loads the real extension in the real Chrome and has it ping the helper registered by the file named in the first argument.
import { spawn } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join } from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const CHROME = ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/usr/bin/google-chrome',
  `${process.env.ProgramFiles}\\Google\\Chrome\\Application\\chrome.exe`].find((p) => existsSync(p));
const profile = mkdtempSync(join(tmpdir(), 'tapedeck-real-'));
if (process.platform !== 'win32') { // Windows has one register for every profile
  mkdirSync(join(profile, 'NativeMessagingHosts'));
  copyFileSync(process.argv[2], join(profile, 'NativeMessagingHosts', basename(process.argv[2])));
}
const chrome = spawn(CHROME, ['--headless=new', '--disable-gpu', '--no-first-run', '--remote-debugging-pipe', '--enable-unsafe-extension-debugging',
  `--user-data-dir=${profile}`, 'about:blank'], { stdio: ['ignore', 'ignore', 'inherit', 'pipe', 'pipe'] });
const gone = new Promise((resolve) => { chrome.once('exit', resolve); });

const waiting = new Map();
let nextId = 0, unread = '';
chrome.stdio[4].on('data', (data) => {
  const messages = (unread + data).split('\0');
  unread = messages.pop();
  for (const { id, result, error } of messages.map((m) => JSON.parse(m))) {
    if (error) waiting.get(id)?.reject(new Error(error.message)); else waiting.get(id)?.resolve(result);
  }
});
const call = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
  waiting.set(++nextId, { resolve, reject });
  chrome.stdio[3].write(`${JSON.stringify({ id: nextId, method, params, sessionId })}\0`);
});

try {
  const { id } = await call('Extensions.loadUnpacked', { path: fileURLToPath(new URL('../extension', import.meta.url)) });
  const { targetId } = await call('Target.createTarget', { url: `chrome-extension://${id}/app.html` });
  const { sessionId } = await call('Target.attachToTarget', { targetId, flatten: true });
  const evaluate = async (expression) => {
    const { result, exceptionDetails } = await call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }, sessionId);
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
    return result.value;
  };
  for (let i = 0; i < 100 && !(await evaluate('document.readyState === "complete" && !!globalThis.chrome?.runtime?.connectNative')); i++) await wait(50);
  const reply = await evaluate(`new Promise((resolve) => {
    const port = chrome.runtime.connectNative('dev.godofshinobi.tapedeck');
    port.onMessage.addListener(resolve);
    port.onDisconnect.addListener(() => resolve({ problem: chrome.runtime.lastError?.message }));
    port.postMessage({ type: 'ping' });
  })`);
  const notice = await evaluate('document.getElementById("notice").textContent');
  console.log(JSON.stringify({ ...reply, notice }));
} finally {
  chrome.kill();
  await gone;
  rmSync(profile, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 });
}
