// Builds the website into _site: the page, a demo made from the real extension, and the download.
import { execFileSync } from 'node:child_process';
import { cpSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const out = `${root}_site`;

function change(file, from, to) {
  const text = readFileSync(file, 'utf8');
  if (!text.includes(from)) throw new Error(`${file} no longer contains: ${from}`);
  writeFileSync(file, text.replace(from, () => to));
}

rmSync(out, { recursive: true, force: true });
cpSync(`${root}site/public`, out, { recursive: true });
mkdirSync(`${out}/demo`, { recursive: true });
for (const file of ['app.html', 'app.css', 'app.js', 'links.js', 'state.js']) cpSync(`${root}extension/${file}`, `${out}/demo/${file}`);
renameSync(`${out}/demo.js`, `${out}/demo/demo.js`);
renameSync(`${out}/demo.css`, `${out}/demo/demo.css`);
renameSync(`${out}/demo/app.html`, `${out}/demo/index.html`);

// The demo talks to demo.js instead of the helper, and its pictures are ours.
const policy = readFileSync(`${out}/index.html`, 'utf8').match(/<meta http-equiv="Content-Security-Policy".*>/)[0];
change(`${out}/demo/index.html`, '<meta charset="utf-8">', `<meta charset="utf-8">\n  ${policy}\n  <meta name="robots" content="noindex">`);
change(`${out}/demo/index.html`, '<link rel="stylesheet" href="app.css">', '<link rel="stylesheet" href="app.css">\n  <link rel="stylesheet" href="demo.css">');
change(`${out}/demo/index.html`, '<script type="module" src="app.js">', '<script src="demo.js"></script>\n  <script type="module" src="app.js">');
change(`${out}/demo/state.js`, 'const PICTURES = /^https:', 'const PICTURES = /^\\.\\.\\/clips\\/|^https:');

writeFileSync(`${out}/commit.txt`, `${process.env.GITHUB_SHA ?? 'not published'}\n`); // so that public-install.yml knows what is online
execFileSync('tar', ['-czf', `${out}/tape-deck.tar.gz`, '--exclude', '__pycache__', '--exclude', '.locks', '--exclude', '.logins', '-C', root, 'extension', 'helper'],
  { env: { ...process.env, COPYFILE_DISABLE: '1' } });
