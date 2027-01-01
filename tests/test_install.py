import base64, hashlib, io, json, os, re, signal, subprocess, sys, tarfile, tempfile, time, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'helper'))
from xvs_host import read_message, write_message  # noqa: E402

INSTALLER = os.path.join(ROOT, 'helper', 'install.sh')
APP = 'Library/Application Support/Tape Deck' if sys.platform == 'darwin' else '.local/share/tape-deck'
with open(INSTALLER) as f:
    PYTHON_VERSION = re.search(r'^python_version=(\S+)$', f.read(), re.M)[1]

# Stands in for the Python the installer downloads, so that these tests stay off the network.
# "pip" adds a line to a file beside it, which is how the tests see an update, and can be told to fail or to hang.
FAKE_PYTHON = f'''#!/bin/sh
case "$*" in
  *"-m pip --version"*) [ ! -e "$0.broken" ] ;;
  *"-m pip"*)
    echo "$* config=$PIP_CONFIG_FILE" >> "$0.log"
    [ ! -e "$0.hang" ] || {{ touch "{{HOME}}/hanging"; sleep 20; }}
    case "$*" in *--force-reinstall*) ;; *) [ ! -e "$0.offline" ] || exit 0 ;; esac  # as pip does when it has a version already
    [ ! -e "$0.fail" ] && [ ! -e "$0.offline" ] ;;
  *imageio_ffmpeg*) echo "$(dirname "$0")/ffmpeg" ;;
  *yt_dlp*) echo 2026.12.12 ;;
  *pyexpat*) [ ! -e "$0.noxml" ] ;;
  *) exec "{sys.executable}" "$@" ;;
esac
'''.replace('{HOME}', '$HOME')


def program(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)
    os.chmod(path, 0o755)


def fake_python(folder):
    program(os.path.join(folder, 'bin', 'python3'), FAKE_PYTHON)
    program(os.path.join(folder, 'bin', 'ffmpeg'), '#!/bin/sh\necho ffmpeg\n')


def runtimes(home):
    app = os.path.join(home, APP)
    return sorted(n for n in os.listdir(app) if n.startswith('runtime-')) if os.path.isdir(app) else []


def current(home, *path):
    """A path inside the copy that Chrome's helper starts from."""
    with open(os.path.join(home, APP, 'run.sh')) as f:
        return os.path.join(home, APP, re.search(r'^# runtime: (.+)$', f.read(), re.M)[1], *path)


def installed(home):
    """An earlier install, good enough for the installer to build on without downloading Python."""
    name = f'runtime-{PYTHON_VERSION}.before'
    fake_python(os.path.join(home, APP, name, 'python'))
    program(os.path.join(home, APP, 'run.sh'), f'#!/bin/bash\n# runtime: {name}\nexit 0\n')


@unittest.skipIf(os.name == 'nt', 'install.sh is for Mac and Linux')
class InstallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        offline = tempfile.TemporaryDirectory()
        cls.addClassCleanup(offline.cleanup)
        cls.offline = offline.name
        program(os.path.join(cls.offline, 'curl'), '#!/bin/sh\nexit 6\n')

    def install(self, home, check=True, tools=None):
        """Only what every Mac has is on PATH, after any stand-ins in `tools`, and nothing reaches the internet."""
        path = os.pathsep.join(([tools] if tools else []) + [self.offline, '/usr/bin', '/bin', '/usr/sbin', '/sbin'])
        return subprocess.run(['bash', INSTALLER], check=check, capture_output=True, text=True, timeout=60,
                              env={'HOME': home, 'PATH': path})

    def test_registers_a_helper_chrome_can_start(self):
        with tempfile.TemporaryDirectory() as home:
            installed(home)
            self.install(home)
            sub = ('Library/Application Support/Google/Chrome' if sys.platform == 'darwin'
                   else '.config/google-chrome')
            with open(os.path.join(home, sub, 'NativeMessagingHosts', 'dev.godofshinobi.xvs.json')) as f:
                host = json.load(f)
            with open(os.path.join(ROOT, 'extension', 'manifest.json')) as f:
                key = base64.b64decode(json.load(f)['key'])
            ext_id = ''.join(chr(ord('a') + int(c, 16)) for c in hashlib.sha256(key).hexdigest()[:32])
            self.assertEqual(host['allowed_origins'], [f'chrome-extension://{ext_id}/'])
            self.assertEqual((host['name'], host['type']), ('dev.godofshinobi.xvs', 'stdio'))

            # macOS can stop Chrome running scripts kept in Documents, so the helper must be copied out of the repo
            self.assertTrue(host['path'].startswith(home), host['path'])
            with open(host['path']) as f:
                self.assertNotIn(ROOT, f.read())

            ping = io.BytesIO(); write_message(ping, {'type': 'ping'})
            out = subprocess.run([host['path']], input=ping.getvalue(), capture_output=True,
                                 env={}, timeout=20).stdout
            reply = read_message(io.BytesIO(out))
            self.assertTrue(reply['ytdlp'])
            self.assertTrue(reply['ffmpeg'])

    OLD_APP = ('Library', 'Application Support', 'X Video Saver') if sys.platform == 'darwin' else ('.local', 'share', 'x-video-saver')

    def stopped(self, home):
        """Runs the installer, expects it to stop before changing anything, and returns what it said."""
        everything = lambda: sorted(os.path.join(d, n) for d, dirs, names in os.walk(home) for n in dirs + names)
        before = everything()
        done = self.install(home, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(everything(), before)
        return done.stderr

    def test_waits_for_the_old_helper_to_finish(self):
        with tempfile.TemporaryDirectory(suffix=' José a+b [1] (x)') as home:
            self.put(home, 'Downloads', 'X Videos', 'a.mp4')
            self.put(home, *self.OLD_APP, 'xvs_host.py')
            helper = os.path.join(home, *self.OLD_APP, 'xvs_host.py')
            with open(helper, 'w') as f:
                f.write('import sys; print(1, flush=True); sys.stdin.read()')
            with subprocess.Popen([sys.executable, helper], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as running:
                running.stdout.readline()
                said = self.stopped(home)
                self.assertIn('close the X Video Saver tab', said)
                self.assertIn('downloads', said)
                running.stdin.close()
            self.install_over(home)
            self.assertEqual(os.listdir(os.path.join(home, 'Downloads')), ['Tape Deck'])

    def test_a_file_in_the_way_of_the_videos_folder_stops_it(self):
        with tempfile.TemporaryDirectory() as home:
            self.put(home, 'Downloads', 'Tape Deck')
            self.put(home, 'Downloads', 'X Videos', 'a.mp4')
            self.assertIn('Downloads/Tape Deck is a file', self.stopped(home))

    def test_a_move_that_fails_is_explained(self):
        with tempfile.TemporaryDirectory() as home:
            self.put(home, 'Downloads', 'X Videos', 'a.mp4')
            self.put(home, *self.OLD_APP)  # a file where the old helper's folder would be does not matter
            installed(home)
            os.chmod(os.path.join(home, 'Downloads'), 0o500)
            try:
                done = self.install(home, check=False)
            finally:
                os.chmod(os.path.join(home, 'Downloads'), 0o700)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn('still in Downloads/X Videos', done.stderr)
            self.assertNotIn('are now in', done.stdout)

    def test_videos_another_run_already_moved_are_no_problem(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            installed(home)
            self.put(home, 'Downloads', 'X Videos', 'a.mp4')
            program(os.path.join(tools, 'mv'), '#!/bin/sh\n/bin/mv "$@" || exit\ncase "$*" in *Videos*) exit 1 ;; esac\n')
            done = self.install(home, tools=tools)
            self.assertNotIn('Could not move', done.stderr)
            self.assertIn('helper is ready', done.stdout)

    def install_over(self, home):
        installed(home)
        return self.install(home).stdout

    def put(self, *path):
        os.makedirs(os.path.join(*path[:-1]), exist_ok=True)
        with open(os.path.join(*path), 'w') as f:
            f.write(path[-1])

    def test_videos_and_helper_from_before_the_rename_move_over(self):
        with tempfile.TemporaryDirectory() as home:
            old_app = os.path.join(home, *(('Library', 'Application Support', 'X Video Saver') if sys.platform == 'darwin' else ('.local', 'share', 'x-video-saver')))
            for name in ('xvs_host.py', 'run.sh'):
                self.put(old_app, name)
            self.put(old_app, '.locks', '1.lock')
            for name in ('a.mp4', '.saved.jsonl'):
                self.put(home, 'Downloads', 'X Videos', name)
            self.assertIn('Downloads/Tape Deck', self.install_over(home))
            self.assertEqual(os.listdir(os.path.join(home, 'Downloads')), ['Tape Deck'])
            self.assertEqual(sorted(os.listdir(os.path.join(home, 'Downloads', 'Tape Deck'))), ['.saved.jsonl', 'a.mp4'])
            self.assertFalse(os.path.exists(old_app))

    def test_nothing_is_merged_or_deleted_when_both_folders_exist(self):
        with tempfile.TemporaryDirectory() as home:
            old_app = os.path.join(home, *(('Library', 'Application Support', 'X Video Saver') if sys.platform == 'darwin' else ('.local', 'share', 'x-video-saver')))
            self.put(old_app, 'mine.txt')
            self.put(home, 'Downloads', 'X Videos', 'a.mp4')
            self.put(home, 'Downloads', 'Tape Deck', 'b.mp4')
            self.assertIn('X Videos', self.install_over(home))
            self.assertEqual(os.listdir(os.path.join(home, 'Downloads', 'X Videos')), ['a.mp4'])
            self.assertEqual(os.listdir(os.path.join(home, 'Downloads', 'Tape Deck')), ['b.mp4'])
            self.assertEqual(os.listdir(old_app), ['mine.txt'])

    def network(self, tools, flag=None):
        """A curl that hands out a stand-in Python, and a checksum tool that accepts it."""
        fake_python(os.path.join(tools, 'python'))
        if flag:
            program(os.path.join(tools, 'python', 'bin', f'python3.{flag}'), '')
        with tarfile.open(os.path.join(tools, 'python.tar.gz'), 'w:gz') as tar:
            tar.add(os.path.join(tools, 'python'), 'python')
        program(os.path.join(tools, 'curl'), f'#!/bin/sh\necho "$*" >> {tools}/asked\nwhile [ "$1" != -o ]; do shift; done\ncp {tools}/python.tar.gz "$2"\n')
        program(os.path.join(tools, 'shasum'), f'#!/bin/sh\ncat >> {tools}/sums\n')

    def lines(self, *path):
        try:
            with open(os.path.join(*path)) as f:
                return f.read().splitlines()
        except FileNotFoundError:
            return []

    def test_downloads_its_own_python_once(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            self.network(tools)
            self.assertIn('about 70 MB' if sys.platform == 'darwin' else 'about 120 MB', self.install(home, tools=tools).stdout)
            self.install(home, tools=tools)
            asked = self.lines(tools, 'asked')
            self.assertEqual(len(asked), 1, asked)
            self.assertIn('https://github.com/astral-sh/python-build-standalone/releases/download/', asked[0])
            self.assertRegex(self.lines(tools, 'sums')[0], r'^[0-9a-f]{64}  ')
            updates = self.lines(current(home, 'python', 'bin', 'python3.log'))
            self.assertEqual(len(updates), 4)  # running it again brings yt-dlp up to date
            for flag in ('-I ', '--upgrade', '--isolated', '--only-binary :all:', 'config=/dev/null'):
                self.assertIn(flag, updates[1])
            self.assertEqual([n for n in os.listdir(os.path.join(home, APP)) if 'download' in n or 'tar' in n], [])

    def test_a_python_that_no_longer_starts_is_replaced(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            self.network(tools)
            installed(home)
            program(current(home, 'python', 'bin', 'python3.broken'), '')
            self.install(home, tools=tools)
            self.assertEqual(len(self.lines(tools, 'asked')), 1)

    def refused(self, curl, existing=False):
        """Runs the installer with a stand-in curl, and returns what it said and what is in the home folder after."""
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            program(os.path.join(tools, 'curl'), curl)
            if existing:
                program(os.path.join(home, APP, 'run.sh'), 'works')
            done = self.install(home, check=False, tools=tools)
            self.assertNotEqual(done.returncode, 0)
            return done.stderr, sorted(os.path.relpath(os.path.join(d, n), home) for d, _, names in os.walk(home) for n in names)

    def test_a_download_that_was_tampered_with_is_refused(self):
        said, left = self.refused('#!/bin/sh\nwhile [ "$1" != -o ]; do shift; done\necho junk > "$2"\n')
        self.assertIn('not the file it should be', said)
        self.assertEqual(left, [])

    def test_no_internet_leaves_an_earlier_install_alone(self):
        said, left = self.refused('#!/bin/sh\nexit 6\n', existing=True)
        self.assertIn('internet connection', said)
        self.assertEqual(left, [os.path.join(APP, 'run.sh')])

    def everything(self, home):
        return {os.path.join(d, n): self.lines(d, n) for d, _, names in os.walk(home) for n in names if n != 'hanging'}

    def test_a_failed_update_changes_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            installed(home)
            program(current(home, 'python', 'bin', 'python3.fail'), '')
            before = self.everything(home)
            done = self.install(home, check=False)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('internet connection and free space', done.stderr)
            self.assertEqual(self.everything(home), before)

    def test_an_update_without_internet_does_not_claim_to_have_worked(self):
        with tempfile.TemporaryDirectory() as home:
            installed(home)
            program(current(home, 'python', 'bin', 'python3.offline'), '')
            before = self.everything(home)
            done = self.install(home, check=False)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('internet connection', done.stderr)
            self.assertNotIn('ready', done.stdout)
            self.assertEqual(self.everything(home), before)

    def test_tools_that_cannot_be_downloaded_are_explained(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            self.network(tools, 'fail')
            done = self.install(home, check=False, tools=tools)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('internet connection', done.stderr)
            self.assertEqual(runtimes(home), [])

    def test_a_damaged_copy_is_replaced_by_a_fresh_one(self):
        for flag in ('fail', 'noxml'):
            with self.subTest(flag), tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
                self.network(tools)
                installed(home)
                program(current(home, 'python', 'bin', f'python3.{flag}'), '')
                self.install(home, tools=tools)
                self.assertEqual(len(self.lines(tools, 'asked')), 1)
                self.assertFalse(os.path.exists(current(home, 'python', 'bin', f'python3.{flag}')))

    def test_a_copy_that_does_not_work_is_not_used(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            installed(home)
            program(current(home, 'python', 'bin', 'python3.noxml'), '')
            self.network(tools, 'noxml')
            before = self.everything(home)
            done = self.install(home, check=False, tools=tools)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('does not run on this computer', done.stderr)
            self.assertEqual(self.everything(home), before)

    def test_stopping_an_update_changes_nothing(self):
        for stop in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
            with self.subTest(stop), tempfile.TemporaryDirectory() as home:
                installed(home)
                program(current(home, 'python', 'bin', 'python3.hang'), '')
                before = self.everything(home)
                running = subprocess.Popen(['bash', INSTALLER], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True,
                                           env={'HOME': home, 'PATH': f'{self.offline}:/usr/bin:/bin:/usr/sbin:/sbin'})
                for _ in range(200):
                    if os.path.exists(os.path.join(home, 'hanging')):
                        break
                    time.sleep(0.05)
                os.killpg(running.pid, stop)  # the way Terminal does it, to everything it started
                said = running.communicate(timeout=30)[1]
                self.assertNotEqual(running.returncode, 0)
                self.assertNotIn('internet', said)
                self.assertEqual(self.everything(home), before)

    def test_older_copies_are_cleared_away_unless_in_use(self):
        with tempfile.TemporaryDirectory(suffix=' José') as home:
            installed(home)
            app, hour_ago = os.path.join(home, APP), time.time() - 7200
            for name in ('runtime-3.12.0.old', 'runtime-3.12.0.busy', 'runtime-3.12.0.new'):
                program(os.path.join(app, name, 'xvs_host.py'), 'import sys; print(1, flush=True); sys.stdin.read()')
                if not name.endswith('new'):  # one just made may belong to another installer that is still running
                    os.utime(os.path.join(app, name), (hour_ago, hour_ago))
            with subprocess.Popen([sys.executable, os.path.join(app, 'runtime-3.12.0.busy', 'xvs_host.py')], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as busy:
                busy.stdout.readline()
                self.install(home)
                left = runtimes(home)
                busy.stdin.close()
            self.assertNotIn('runtime-3.12.0.old', left)
            self.assertIn('runtime-3.12.0.busy', left)
            self.assertIn('runtime-3.12.0.new', left)
            self.assertIn(os.path.basename(current(home)), left)

    def test_an_old_copy_that_cannot_be_deleted_does_not_stop_the_rest(self):
        with tempfile.TemporaryDirectory() as home:
            installed(home)
            app, hour_ago = os.path.join(home, APP), time.time() - 7200
            locked = os.path.join(app, 'runtime-3.12.0.a', 'locked')
            self.put(locked, 'file'); self.put(app, 'runtime-3.12.0.b', 'file')
            for name in ('runtime-3.12.0.a', 'runtime-3.12.0.b'):
                os.utime(os.path.join(app, name), (hour_ago, hour_ago))
            os.chmod(locked, 0o500)
            try:
                done = self.install(home, check=False)
            finally:
                os.chmod(locked, 0o700)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn('helper is ready', done.stdout)
            self.assertNotIn('runtime-3.12.0.b', runtimes(home))

    def registration(self, home):
        chrome = 'Library/Application Support/Google/Chrome' if sys.platform == 'darwin' else '.config/google-chrome'
        return os.path.join(home, chrome, 'NativeMessagingHosts', 'dev.godofshinobi.xvs.json')

    def test_the_files_chrome_reads_are_swapped_whole(self):
        with tempfile.TemporaryDirectory() as home:
            self.install_over(home)
            self.put(home, APP, 'xvs_host.py')  # where the first version kept it
            for path in (os.path.join(home, APP, 'run.sh'), self.registration(home)):
                with open(path) as old:  # still the old file, if it was replaced and not written over
                    before = old.read()
                    self.install(home)
                    old.seek(0)
                    self.assertEqual(old.read(), before)
                    self.assertNotEqual(os.fstat(old.fileno()).st_ino, os.stat(path).st_ino)
            self.assertFalse(os.path.exists(os.path.join(home, APP, 'xvs_host.py')))

    def test_stopping_just_after_the_switch_keeps_the_new_copy(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            installed(home)
            program(os.path.join(tools, 'mv'), '#!/bin/sh\n/bin/mv "$@"\ncase "$*" in *run.sh*) kill -TERM $PPID ;; esac\n')
            done = self.install(home, check=False, tools=tools)
            self.assertNotEqual(done.returncode, 0)
            self.assertNotIn('Nothing was changed', done.stderr)
            self.assertIn('again to finish', done.stderr)
            self.assertFalse(current(home).endswith('.before'))
            self.assertTrue(os.path.exists(current(home, 'xvs_host.py')))
            self.assertFalse(os.path.exists(self.registration(home)))  # so Chrome is never sent to a run.sh that is not there
            self.install(home)
            self.assertTrue(os.path.exists(self.registration(home)))

    def test_tabs_on_an_older_and_a_newer_copy_take_turns(self):
        with tempfile.TemporaryDirectory() as home:
            self.install_over(home)
            with subprocess.Popen([os.path.join(home, APP, 'run.sh')], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={'HOME': home}) as helper:
                write_message(helper.stdin, {'type': 'download', 'items': [{'id': '1', 'url': 'https://x.com/a/status/1'}]})
                while read_message(helper.stdout).get('state') not in ('failed', 'saved'):
                    pass
                helper.stdin.close()
            self.assertEqual(os.listdir(os.path.join(home, APP, '.locks')), ['1.lock'])  # not in the copy's own folder

    def test_an_old_tab_opened_during_the_download_keeps_its_videos_in_place(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            installed(home)
            self.put(home, 'Downloads', 'X Videos', 'a.mp4')
            # Nothing at the first look, the old helper at the second.
            program(os.path.join(tools, 'ps'), f'#!/bin/sh\n[ ! -e {tools}/looked ] || echo "python3 {home}/{"/".join(self.OLD_APP)}/xvs_host.py"\ntouch {tools}/looked\n')
            done = self.install(home, tools=tools)
            self.assertEqual(os.listdir(os.path.join(home, 'Downloads')), ['X Videos'])
            self.assertIn('still in Downloads/X Videos', done.stdout + done.stderr)

    def test_runs_whatever_cdpath_says(self):
        with tempfile.TemporaryDirectory() as home:
            installed(home)
            done = subprocess.run(['bash', 'helper/install.sh'], cwd=ROOT, capture_output=True, text=True,
                                  env={'HOME': home, 'PATH': f'{self.offline}:/usr/bin:/bin:/usr/sbin:/sbin', 'CDPATH': ROOT})
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_other_computers_are_told_it_is_not_for_them_yet(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            program(os.path.join(tools, 'uname'), '#!/bin/sh\necho MINGW64_NT\n')
            done = self.install(home, check=False, tools=tools)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Mac and Linux', done.stderr)
            self.assertIn('install.ps1', done.stderr)
            self.assertEqual(os.listdir(home), [])

if __name__ == '__main__':
    unittest.main()
