"""Builds the website, and runs the installer it offers against stand-ins for the network."""
import functools, http.server, json, os, re, socket, subprocess, sys, tarfile, tempfile, threading, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_install import APP, ROOT, current, installed, program  # noqa: E402
import test_install_windows as windows  # noqa: E402
from tapedeck import MAX_PLAY  # noqa: E402
from test_page import CHROME  # noqa: E402

SITE = os.path.join(ROOT, '_site')
FOLDER = 'Tape Deck for Chrome'


def setUpModule():
    with tempfile.TemporaryDirectory(prefix='.deno', dir=os.path.join(ROOT, 'helper')):  # as Deno's own files, after a run from this folder
        subprocess.run(['node', os.path.join(ROOT, 'site', 'build.mjs')], check=True)


class SiteTest(unittest.TestCase):

    def read(self, *path):
        with open(os.path.join(SITE, *path), encoding='utf-8') as f:
            return f.read()

    def test_the_download_holds_the_extension_and_the_helper_only(self):
        with tarfile.open(os.path.join(SITE, 'tapedeck.tar.gz')) as tar:
            names = tar.getnames()
        self.assertEqual({n.split('/')[0] for n in names}, {'extension', 'helper'})
        self.assertIn('extension/manifest.json', names)
        self.assertIn('helper/install.sh', names)
        self.assertEqual([n for n in names if '/.' in n or '__pycache__' in n or '/._' in n], [])

    def test_the_page_loads_nothing_from_other_sites(self):
        for page in ('index.html', 'demo/index.html'):
            html = self.read(page)
            self.assertIn("default-src 'self'", html)
            loaded = re.findall(r'<(?:script|img|iframe|video|link(?! rel="canonical"))\b[^>]*\b(?:src|href)="([^"]+)"', html)
            self.assertTrue(loaded)
            for url in loaded:
                self.assertNotIn('//', url)
                folder = os.path.dirname(os.path.join(SITE, page))
                self.assertTrue(os.path.exists(os.path.join(folder, url)), url)

    def test_the_page_gives_the_limit_of_the_tv(self):
        where = re.search(r'<dt>Where do the videos go\?</dt><dd>(.*?)</dd>', self.read('index.html'))[1]
        self.assertIn(f'up to {MAX_PLAY // 1024 ** 2} MB', where)

    def test_the_lines_people_copy_are_files_we_serve(self):
        lines = [x.replace('<wbr>', '') for x in re.findall(r'<code>([^\n]*?)</code>', self.read('index.html'))]
        self.assertEqual(lines, ['curl -fsSL https://tapedeck.godofshinobi.dev/install.sh | bash', 'irm https://tapedeck.godofshinobi.dev/install.ps1 | iex'])
        for name in ('install.sh', 'install.ps1'):
            self.assertTrue(os.path.exists(os.path.join(SITE, name)))


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128  # Python 3.13 has 5, too few for Chrome: Windows refuses the rest, and others leave them waiting


class WithSteps(http.server.SimpleHTTPRequestHandler):
    """The website, with our steps added to each page."""
    def do_GET(self):
        path = os.path.join(SITE, self.path.lstrip('/'))
        if self.path == '/pause':
            self.server.pauses.append(time.monotonic())
            if self.server.loses(len(self.server.pauses)):
                return  # no answer, as when a busy computer drops a connection
            time.sleep(0.025)
            body, kind = b'', 'text/plain'
        elif self.path == '/steps.js':
            body, kind = self.server.steps.encode(), 'text/javascript'
        elif path.endswith('.html'):
            with open(path, 'rb') as f:
                body, kind = f.read().replace(b'</body>', b'<script src="/steps.js"></script></body>'), 'text/html'
        else:
            return super().do_GET()
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


@unittest.skipUnless(CHROME, 'needs Google Chrome')
class InChromeTest(unittest.TestCase):
    def run_page(self, page, steps, loses=lambda number: False):
        with Server(('127.0.0.1', 0), functools.partial(WithSteps, directory=SITE)) as server:
            server.pauses, server.loses = [], loses
            server.steps = """(async () => {
                if (parent !== window) return; // the demo inside the page
                const $ = (id) => document.getElementById(id), r = [], ok = (name, good) => r.push((good ? 'ok ' : 'FAIL ') + name);
                // Chrome skips ahead through setTimeout here, faster than a slow computer can draw the page. /pause takes real time, and is asked again when it gets lost.
                const pause = () => fetch('/pause').catch(pause);
                const until = async (good, rounds = 600) => { for (let i = 0; i < rounds && !good(); i++) { await new Promise((f) => setTimeout(f, 50)); await pause(); } return good(); };
                try { %s } catch (e) { r.push('FAIL threw ' + e.message); }
                document.documentElement.dataset.result = r.join('|');
            })()""" % steps
            threading.Thread(target=server.serve_forever, daemon=True).start()
            dom = subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--disable-features=MacAppCodeSignClone', '--virtual-time-budget=60000',
                                  '--dump-dom', f'http://127.0.0.1:{server.server_port}/{page}'], capture_output=True, encoding='utf-8', timeout=90).stdout
            server.shutdown()
        found = re.search(r'data-result="([^"]*)"', dom)
        self.assertTrue(found, 'the page did not finish')
        self.assertFalse([x for x in found[1].split('|') if not x.startswith('ok ')], found[1])
        return server.pauses

    def test_waiting_takes_real_time_even_when_connections_are_lost(self):
        for name, loses in (('none', lambda number: False), ('most', lambda number: number % 4)):
            with self.subTest(name):
                asked = self.run_page('index.html', "ok('waited', await until(() => false, 100) === false);", loses)
                self.assertGreater(asked[-1] - asked[0], 2.4)  # so its usual 600 rounds take 15 seconds

    def test_the_server_turns_nobody_away_while_it_is_busy(self):
        with Server(('127.0.0.1', 0), WithSteps) as server:
            for _ in range(40):
                self.addCleanup(socket.create_connection(server.server_address, timeout=5).close)

    def test_the_demo_saves_its_three_tapes_and_plays_one(self):
        self.run_page('demo/index.html', """
            ok('ready', await until(() => !$('go').disabled));
            $('cookies').click(); await until(() => $('cookies').checked);
            $('go').click();
            ok('leaving is not questioned', dispatchEvent(new Event('beforeunload', { cancelable: true })));
            ok('three saved', await until(() => document.querySelectorAll('#rows .saved').length === 3));
            ok('the login stays on', $('cookies').checked); ok('nothing to complain about: ' + $('notice').textContent, !$('notice').textContent);
            document.querySelector('#rows .saved .watch').click();
            ok('plays', await until(() => $('tv-video').src.startsWith('blob:')));""")

    def test_the_page_picks_the_right_system_copies_the_line_and_fits_the_demo(self):
        system = {'darwin': 'mac', 'win32': 'windows'}.get(sys.platform, 'linux')
        line = 'irm https://tapedeck.godofshinobi.dev/install.ps1 | iex' if windows.WINDOWS else 'curl -fsSL https://tapedeck.godofshinobi.dev/install.sh | bash'
        self.run_page('index.html', f'const line = {line!r};' + """
            ok('system', await until(() => $('%s').checked));
            ok('the demo fits', await until(() => parseInt($('demo').style.height) > 300));
            let copied, allowed = true; // the real clipboard does not keep up with this clock
            Object.defineProperty(navigator, 'clipboard', { value: { writeText: async (text) => { if (!allowed) throw 1; copied = text; } } });
            const button = [...document.querySelectorAll('.line button')].find((b) => b.offsetParent); ok('there to press', button); button.click();
            ok('says so', await until(() => button.textContent === 'Copied')); ok('copied the line', copied === line);
            allowed = false; await until(() => button.textContent === 'Copy'); button.click();
            ok('or selects it', await until(() => button.textContent === 'Selected')); ok('selected', String(getSelection()).includes(line));
            ok('invites', !$('try').querySelector('[hidden]'));""" % system)

    def test_nothing_is_offered_that_needs_javascript_when_there_is_none(self):
        with open(os.path.join(SITE, 'index.html'), encoding='utf-8') as f:
            html = f.read()
        self.assertEqual(set(re.findall(r'<button type="button"([^>]*)>Copy', html)), {' hidden'})
        self.assertIn('<span hidden>Press the yellow button.</span>', html)
        self.assertIn('<noscript>', html)


@unittest.skipIf(windows.WINDOWS, 'install.sh is for Mac and Linux')
class InstallLineTest(unittest.TestCase):
    def install(self, home, tools, check=True, script=None):
        if script is None:
            with open(os.path.join(SITE, 'install.sh'), encoding='utf-8') as f:
                script = f.read()
        done = subprocess.run(['bash'], input=script, check=check, capture_output=True, text=True, timeout=60,  # the way `curl ... | bash` runs it
                              env={'HOME': home, 'PATH': f'{tools}:/usr/bin:/bin:/usr/sbin:/sbin'})
        self.assertEqual(os.listdir(os.path.join(tools, 'temporary')), [])
        return done

    def computer(self, download=os.path.join(SITE, 'tapedeck.tar.gz')):
        home, tools = tempfile.TemporaryDirectory(suffix=' of someone'), tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup); self.addCleanup(tools.cleanup)
        installed(home.name)
        program(os.path.join(tools.name, 'curl'), f'#!/bin/sh\necho "$*" >> {tools.name}/asked\nwhile [ "$1" != -o ]; do shift; done\ncp "{download}" "$2"\n')
        for name in ('open', 'xdg-open'):
            program(os.path.join(tools.name, name), f'#!/bin/sh\necho "$*" > {tools.name}/opened\n')
        # A Mac's mktemp does not look at TMPDIR, and we want to see what is left behind.
        os.mkdir(os.path.join(tools.name, 'temporary'))
        program(os.path.join(tools.name, 'mktemp'), f'#!/bin/sh\n[ "$*" = -d ] && set -- -d {tools.name}/temporary/XXXXXX\nexec /usr/bin/mktemp "$@"\n')
        return home.name, tools.name

    def test_one_line_sets_everything_up_and_again_updates_it(self):
        home, tools = self.computer()
        folder = os.path.join(home, FOLDER)
        for _ in range(2):
            out = self.install(home, tools).stdout
            self.assertIn(folder, out)
            with open(os.path.join(folder, 'manifest.json')) as f:
                self.assertEqual(json.load(f)['name'], 'Tape Deck')
            self.assertFalse(os.path.exists(os.path.join(folder, 'extension')))
            self.assertTrue(os.path.exists(os.path.join(home, APP, 'run.sh')))
            os.remove(os.path.join(folder, 'app.js'))  # the second run must bring it back
            program(os.path.join(folder, 'links.js'), 'old')
            program(os.path.join(folder, 'my holiday.mp4'), 'mine')
        self.install(home, tools)
        self.assertTrue(os.path.exists(os.path.join(folder, 'app.js')))
        with open(os.path.join(folder, 'links.js')) as new, open(os.path.join(ROOT, 'extension', 'links.js')) as ours:
            self.assertEqual(new.read(), ours.read())
        with open(os.path.join(folder, 'my holiday.mp4')) as f:
            self.assertEqual(f.read(), 'mine')
        with open(os.path.join(tools, 'opened')) as f:
            self.assertIn(home, f.read())
        with open(os.path.join(tools, 'asked')) as f:
            self.assertIn('https://tapedeck.godofshinobi.dev/tapedeck.tar.gz', f.read())

    def test_a_folder_that_is_not_ours_is_left_alone(self):
        home, tools = self.computer()
        program(os.path.join(home, FOLDER, 'holiday.txt'), 'mine')
        done = self.install(home, tools, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Rename it', done.stderr)
        self.assertEqual(os.listdir(os.path.join(home, FOLDER)), ['holiday.txt'])

    def test_a_failed_update_keeps_the_extension_that_worked(self):
        home, tools = self.computer()
        self.install(home, tools)
        os.remove(os.path.join(home, FOLDER, 'app.js'))  # shows whether the extension was replaced
        program(current(home, 'python', 'bin', 'python3.fail'), '')
        done = self.install(home, tools, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertTrue(os.path.exists(os.path.join(home, FOLDER, 'manifest.json')))
        self.assertFalse(os.path.exists(os.path.join(home, FOLDER, 'app.js')))

    def test_a_folder_that_cannot_be_changed_is_noticed_before_anything_is(self):
        home, tools = self.computer()
        self.install(home, tools)
        before, folder = current(home), os.path.join(home, FOLDER)
        os.chmod(folder, 0o500)
        try:
            done = self.install(home, tools, check=False)
        finally:
            os.chmod(folder, 0o700)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Nothing was changed', done.stderr)
        self.assertNotIn('ready', done.stdout)
        self.assertEqual(current(home), before)

    def test_a_home_folder_that_cannot_be_changed_is_noticed_before_anything_is(self):
        home, tools = self.computer()
        before = current(home)
        os.chmod(home, 0o500)
        try:
            done = self.install(home, tools, check=False)
        finally:
            os.chmod(home, 0o700)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Nothing was changed', done.stderr)
        self.assertEqual(current(home), before)

    def copying_stops_half_way(self, tools):
        program(os.path.join(tools, 'cp'), '#!/bin/sh\ncase "$*" in *"Tape Deck for Chrome"*) echo half > "$HOME/Tape Deck for Chrome/app.js"; '
                'echo "the disk is full" >&2; exit 1 ;; esac\nexec /bin/cp "$@"\n')

    def test_a_first_copy_that_stops_half_way_is_explained_and_works_the_next_time(self):
        home, tools = self.computer()
        self.copying_stops_half_way(tools)
        done = self.install(home, tools, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('the disk is full', done.stderr)
        self.assertIn('run this again', done.stderr)
        os.remove(os.path.join(tools, 'cp'))
        self.install(home, tools)
        self.assertTrue(os.path.exists(os.path.join(home, FOLDER, 'manifest.json')))

    def test_a_first_copy_that_is_interrupted_works_the_next_time(self):
        home, tools = self.computer()
        program(os.path.join(tools, 'cp'), '#!/bin/sh\ncase "$*" in *"Tape Deck for Chrome"*) echo half > "$HOME/Tape Deck for Chrome/app.js"; '
                'kill -INT $PPID; kill -INT $$ ;; esac\nexec /bin/cp "$@"\n')  # Ctrl+C
        self.assertNotEqual(self.install(home, tools, check=False).returncode, 0)
        os.remove(os.path.join(tools, 'cp'))
        self.install(home, tools)
        self.assertGreater(os.path.getsize(os.path.join(home, FOLDER, 'app.js')), 100)

    def test_what_appears_there_during_the_install_is_left_alone(self):
        for made in ('mkdir "$HOME/Tape Deck for Chrome"; echo mine > "$HOME/Tape Deck for Chrome/my holiday.mp4"', 'echo mine > "$HOME/Tape Deck for Chrome"'):
            for copying in ('works', 'fails'):
                with self.subTest(made, copying=copying):
                    home, tools = self.computer()
                    with open(os.path.join(tools, 'curl')) as f:
                        curl = f.read()
                    program(os.path.join(tools, 'curl'), curl + made + '\n')
                    if copying == 'fails':
                        self.copying_stops_half_way(tools)
                    done = self.install(home, tools, check=False)
                    self.assertNotEqual(done.returncode, 0)
                    self.assertIn('run this again', done.stderr)
                    there = os.path.join(home, FOLDER)
                    if os.path.isdir(there):
                        self.assertEqual(os.listdir(there), ['my holiday.mp4'])
                    else:
                        with open(there) as f:
                            self.assertEqual(f.read(), 'mine\n')

    def test_an_update_that_stops_half_way_loses_nothing_and_works_the_next_time(self):
        home, tools = self.computer()
        self.install(home, tools)
        program(os.path.join(home, FOLDER, 'my holiday.mp4'), 'mine')
        self.copying_stops_half_way(tools)
        self.assertNotEqual(self.install(home, tools, check=False).returncode, 0)
        os.remove(os.path.join(tools, 'cp'))
        self.install(home, tools)
        self.assertGreater(os.path.getsize(os.path.join(home, FOLDER, 'app.js')), 100)
        self.assertTrue(os.path.exists(os.path.join(home, FOLDER, 'my holiday.mp4')))

    def test_a_file_of_ours_that_is_read_only_is_updated(self):
        home, tools = self.computer()
        self.install(home, tools)
        links = os.path.join(home, FOLDER, 'links.js')
        program(links, 'old')
        os.chmod(links, 0o400)
        self.install(home, tools)
        self.assertGreater(os.path.getsize(links), 100)

    def test_a_link_to_another_folder_is_left_alone(self):
        for target in ('my own copy', 'nowhere'):
            home, tools = self.computer()
            own = os.path.join(home, 'my own copy')
            program(os.path.join(own, 'manifest.json'), '{"name": "Tape Deck"}')
            os.symlink(os.path.join(home, target), os.path.join(home, FOLDER))
            done = self.install(home, tools, check=False)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Rename it', done.stderr)
            self.assertEqual(os.listdir(own), ['manifest.json'])
            self.assertTrue(os.path.islink(os.path.join(home, FOLDER)))

    def test_not_being_able_to_show_the_folder_is_no_failure(self):
        home, tools = self.computer()
        for name in ('open', 'xdg-open'):
            program(os.path.join(tools, name), '#!/bin/sh\necho no screen >&2; exit 1\n')
        self.assertNotIn('no screen', self.install(home, tools).stderr)

    def test_a_script_cut_off_on_the_way_does_nothing(self):
        home, tools = self.computer()
        with open(os.path.join(SITE, 'install.sh'), encoding='utf-8') as f:
            lines = f.read().splitlines(keepends=True)
        for end in range(1, len(lines)):
            self.install(home, tools, check=False, script=''.join(lines[:end]))
            self.assertFalse(os.path.exists(os.path.join(tools, 'asked')), f'line {end}')
        self.assertFalse(os.path.exists(os.path.join(home, FOLDER)))

    def test_half_a_download_changes_nothing(self):
        with tempfile.NamedTemporaryFile() as half:
            with open(os.path.join(SITE, 'tapedeck.tar.gz'), 'rb') as f:
                half.write(f.read()[:9000]); half.flush()
            home, tools = self.computer(half.name)
            done = self.install(home, tools, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('run this again', done.stderr)
        self.assertFalse(os.path.exists(os.path.join(home, FOLDER)))


@unittest.skipIf(windows.WINDOWS, 'GitHub runs it on Linux')
class OnlineTest(unittest.TestCase):
    """online.sh tells public-install.yml which version the website has."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo, self.copy, self.sites, self.tools = (os.path.join(folder.name, name) for name in ('repo', 'copy', 'sites', 'tools'))
        self.git('init', '-qb', 'main', self.repo, where=folder.name)
        self.old = self.version('old')
        self.git('clone', '-q', self.repo, self.copy)  # it has to fetch what was merged later
        self.new = self.version('new')
        program(os.path.join(self.tools, 'curl'), f'#!/bin/sh\nfor last; do :; done\nexec cat "{self.sites}/now/${{last##*/}}"\n')
        # Each wait brings the next state of the website.
        program(os.path.join(self.tools, 'sleep'), f'#!/bin/sh\necho >> {self.sites}/waits\nif [ -e {self.sites}/next ]; then rm -rf {self.sites}/now; mv {self.sites}/next {self.sites}/now; fi\n')

    def git(self, *command, where=None):
        return subprocess.run(['git', '-c', 'user.name=x', '-c', 'user.email=x@example.com', *command], cwd=where or self.repo,
                              check=True, capture_output=True, text=True).stdout.strip()

    def version(self, text):
        for path in ('extension/app.js', 'helper/install.sh', 'site/public/install.sh', 'site/public/install.ps1'):
            program(os.path.join(self.repo, path), text)
        self.git('add', '-A'); self.git('commit', '-qm', text)
        commit, site = self.git('rev-parse', 'HEAD'), os.path.join(self.sites, text)
        for name in ('install.sh', 'install.ps1'):
            program(os.path.join(site, name), text)
        program(os.path.join(site, 'commit.txt'), commit + '\n')
        subprocess.run(['tar', '-czf', os.path.join(site, 'tapedeck.tar.gz'), '-C', self.repo, 'extension', 'helper'], check=True)
        return commit

    def online(self, wanted, now, then=None, still_cached=None):
        """What online.sh answers, and how often it had to wait."""
        for name, state in (('now', now), ('next', then)):
            if state:
                subprocess.run(['cp', '-R', os.path.join(self.sites, state), os.path.join(self.sites, name)], check=True)
        if still_cached:
            subprocess.run(['cp', os.path.join(self.sites, 'old', still_cached), os.path.join(self.sites, 'now', still_cached)], check=True)
        done = subprocess.run(['bash', os.path.join(ROOT, 'tests', 'online.sh'), wanted], cwd=self.copy, capture_output=True, text=True, timeout=60,
                              env={**os.environ, 'PATH': self.tools + os.pathsep + os.environ['PATH']})
        waits = os.path.join(self.sites, 'waits')
        return done.stdout.strip(), os.path.getsize(waits) if os.path.exists(waits) else 0

    def test_this_version_is_there(self):
        self.assertEqual(self.online(self.new, 'new'), (self.new, 0))

    def test_it_waits_for_this_version(self):
        self.assertEqual(self.online(self.new, 'old', then='new'), (self.new, 1))

    def test_a_newer_version_is_fine_too(self):
        self.assertEqual(self.online(self.old, 'new'), (self.new, 0))

    def test_any_version_is_fine_when_none_is_asked_for(self):
        self.assertEqual(self.online('', 'old'), (self.old, 0))

    def test_it_waits_while_a_part_is_still_the_old_one(self):
        for count, part in enumerate(('install.sh', 'install.ps1', 'tapedeck.tar.gz')):
            with self.subTest(part):
                subprocess.run(['rm', '-rf', os.path.join(self.sites, 'now')], check=True)
                self.assertEqual(self.online(self.new, 'new', then='new', still_cached=part), (self.new, count + 1))

    def test_it_gives_up_in_the_end(self):
        said, waits = self.online(self.new, 'old')
        self.assertEqual(said, '')
        self.assertGreater(waits, 40)


@unittest.skipUnless(windows.WINDOWS, 'install.ps1 is for Windows')
class WindowsInstallLineTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(windows.register, windows.registered())
        windows.register(None)
        for name in ('home', 'tools'):
            folder = tempfile.TemporaryDirectory(suffix=' Jos\u00e9 \u65e5\u672c & co', ignore_cleanup_errors=True)  # Explorer may still show it
            self.addCleanup(folder.cleanup)
            setattr(self, name, folder.name)
        self.local = os.path.join(self.home, 'AppData', 'Local')
        self.app, self.folder = os.path.join(self.local, 'Tape Deck'), os.path.join(self.home, FOLDER)
        name = f"runtime-{windows.python_version('install.ps1')}.before"  # an earlier install, so Python is not downloaded
        self.python = os.path.join(self.app, name, 'python')
        windows.fake_python(self.python)
        with open(os.path.join(self.app, 'run.bat'), 'w') as f:
            f.write(f'@echo off\nrem runtime: {name}\n')
        self.curl(os.path.join(SITE, 'tapedeck.tar.gz'))

    def curl(self, download, also=''):
        windows.exe(os.path.join(self.tools, 'curl.exe'), f"""
import shutil, sys
with open({os.path.join(self.tools, 'asked')!r}, 'a') as f:
    f.write(' '.join(sys.argv[1:]) + '\\n')
shutil.copy({download!r}, sys.argv[sys.argv.index('-o') + 1])
{also}
""")

    def install(self, before=''):
        """The way `irm ... | iex` runs it, on a computer that does not allow script files."""
        system = windows.SYSTEM
        env = {**{k: v for k, v in os.environ.items() if k.upper() != 'PSMODULEPATH'}, 'USERPROFILE': self.home, 'LOCALAPPDATA': self.local,
               'PATH': os.pathsep.join([self.tools, system + r'\System32', system])}
        script = os.path.join(SITE, 'install.ps1')
        return subprocess.run([windows.POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Restricted', '-Command',
                               f"{before} Get-Content -Raw -LiteralPath '{script}' | iex; 'still here'; exit $LASTEXITCODE"],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace', timeout=90, env=env)

    def nothing_is_left_over(self):
        self.assertEqual([n for n in os.listdir(self.local) if n.startswith('tapedeck-')], [])

    def test_one_line_sets_everything_up_and_again_updates_it(self):
        for _ in range(2):
            done = self.install()
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn('still here', done.stdout)  # it must not close the window it was pasted into
            self.assertIn(FOLDER, done.stdout)
            self.assertTrue(os.path.exists(os.path.join(self.folder, 'app.js')))
            self.assertGreater(os.path.getsize(os.path.join(self.folder, 'links.js')), 100)
            self.assertEqual(sorted(os.listdir(os.path.join(self.folder, 'icons'))), sorted(os.listdir(os.path.join(ROOT, 'extension', 'icons'))))
            self.assertTrue(windows.registered())
            self.nothing_is_left_over()
            os.remove(os.path.join(self.folder, 'app.js'))  # the second run must bring it back
            for name in ('links.js', 'my holiday.mp4'):
                with open(os.path.join(self.folder, name), 'w') as f:
                    f.write('mine')
        self.install()
        with open(os.path.join(self.folder, 'my holiday.mp4')) as f:
            self.assertEqual(f.read(), 'mine')
        with open(os.path.join(self.tools, 'asked')) as f:
            self.assertIn('https://tapedeck.godofshinobi.dev/tapedeck.tar.gz', f.read())

    def test_a_folder_that_is_not_ours_is_left_alone(self):
        os.makedirs(self.folder)
        open(os.path.join(self.folder, 'holiday.txt'), 'w').close()
        done = self.install()
        self.assertEqual(done.returncode, 1)
        self.assertIn('Rename it', done.stdout)
        self.assertEqual(os.listdir(self.folder), ['holiday.txt'])

    def test_a_first_copy_that_stops_half_way_is_explained_and_works_the_next_time(self):
        done = self.install('function Copy-Item { [IO.File]::WriteAllText("$env:USERPROFILE\\Tape Deck for Chrome\\app.js", "half"); throw "The disk is full." };')
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn('The disk is full.', done.stdout)
        self.assertIn('run this again', done.stdout)
        self.nothing_is_left_over()
        done = self.install()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertGreater(os.path.getsize(os.path.join(self.folder, 'app.js')), 100)

    def test_what_appears_there_during_the_install_is_left_alone(self):
        video = os.path.join(self.folder, 'my holiday.mp4')
        folder, file = f'os.mkdir({self.folder!r}); open({video!r}, "w").close()', f'open({self.folder!r}, "w").close()'
        for appears in (folder, file):
            self.curl(os.path.join(SITE, 'tapedeck.tar.gz'), also='import os; ' + appears)
            for before in ('', 'function Copy-Item { throw "The disk is full." };'):
                with self.subTest(appears, before=before):
                    done = self.install(before)
                    self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                    self.assertIn('run this again', done.stdout)
                    if appears is file:
                        self.assertTrue(os.path.isfile(self.folder))
                        os.remove(self.folder)
                    else:
                        self.assertEqual(os.listdir(self.folder), ['my holiday.mp4'])
                        os.remove(video); os.rmdir(self.folder)

    def test_a_folder_that_cannot_be_changed_is_noticed_before_anything_is(self):
        self.assertEqual(self.install().returncode, 0)
        before = sorted(os.listdir(self.app))
        subprocess.run(['icacls', self.folder, '/deny', '*S-1-1-0:(WD,AD)'], check=True, capture_output=True)  # nobody may add files
        try:
            done = self.install()
        finally:
            subprocess.run(['icacls', self.folder, '/remove:d', '*S-1-1-0'], check=True, capture_output=True)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn('Nothing was changed', done.stdout)
        self.assertEqual(sorted(os.listdir(self.app)), before)

    def test_a_link_to_another_folder_is_left_alone(self):
        own = os.path.join(self.home, 'my own copy')
        os.makedirs(own)
        with open(os.path.join(own, 'manifest.json'), 'w') as f:
            f.write('{"name": "Tape Deck"}')
        subprocess.run(['cmd', '/c', 'mklink', '/J', self.folder, own], check=True, capture_output=True)
        done = self.install()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn('Rename it', done.stdout)
        self.assertEqual(os.listdir(own), ['manifest.json'])

    def test_a_failed_update_keeps_the_extension_that_worked(self):
        self.assertEqual(self.install().returncode, 0)
        os.remove(os.path.join(self.folder, 'app.js'))  # shows whether the folder was replaced
        for name in os.listdir(self.app):
            if name.startswith('runtime-'):
                open(os.path.join(self.app, name, 'python', 'fail'), 'w').close()
        self.assertEqual(self.install().returncode, 1)
        self.assertTrue(os.path.exists(os.path.join(self.folder, 'manifest.json')))
        self.assertFalse(os.path.exists(os.path.join(self.folder, 'app.js')))
        self.nothing_is_left_over()

    def test_half_a_download_changes_nothing(self):
        half = os.path.join(self.tools, 'half')
        with open(os.path.join(SITE, 'tapedeck.tar.gz'), 'rb') as f, open(half, 'wb') as out:
            out.write(f.read()[:9000])
        self.curl(half)
        done = self.install()
        self.assertEqual(done.returncode, 1)
        self.assertIn('run this again', done.stdout)
        self.assertFalse(os.path.exists(self.folder))
        self.nothing_is_left_over()

    def test_a_computer_that_limits_powershell_is_told_so(self):
        done = self.install("$ExecutionContext.SessionState.LanguageMode = 'ConstrainedLanguage';")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn('This computer does not let the installer run', done.stdout)
        self.assertIn('still here', done.stdout)
        self.assertNotIn('CategoryInfo', done.stdout + done.stderr)
        self.assertFalse(os.path.exists(self.folder))
        self.nothing_is_left_over()


if __name__ == '__main__':
    unittest.main()
