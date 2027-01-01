import base64, hashlib, io, json, os, re, subprocess, sys, tarfile, tempfile, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'helper'))
from xvs_host import read_message, write_message  # noqa: E402

INSTALLER = os.path.join(ROOT, 'helper', 'install.sh')
APP = 'Library/Application Support/Tape Deck' if sys.platform == 'darwin' else '.local/share/tape-deck'
with open(INSTALLER) as f:
    PYTHON = 'python-' + (re.search(r'^python_version=(\S+)$', f.read(), re.M) or ['', 'missing'])[1]

# Stands in for the Python the installer downloads, so that these tests stay off the network.
FAKE_PYTHON = f'''#!/bin/sh
case "$*" in
  *"-m pip"*) echo "$*" >> "$0.log"; [ ! -e "$0.fail" ] ;;
  *imageio_ffmpeg*) echo "$(dirname "$0")/ffmpeg" ;;
  *yt_dlp*) echo 2026.12.12 ;;
  *) exec "{sys.executable}" "$@" ;;
esac
'''


def program(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)
    os.chmod(path, 0o755)


def fake_python(folder):
    program(os.path.join(folder, 'bin', 'python3'), FAKE_PYTHON)
    program(os.path.join(folder, 'bin', 'ffmpeg'), '#!/bin/sh\necho ffmpeg\n')


@unittest.skipIf(os.name == 'nt', 'install.sh is for Mac and Linux')
class InstallTest(unittest.TestCase):
    def install(self, home, check=True, tools=None):
        """Only what every Mac has is on PATH, after any stand-ins in `tools`."""
        path = os.pathsep.join(([tools] if tools else []) + ['/usr/bin', '/bin', '/usr/sbin', '/sbin'])
        return subprocess.run(['bash', INSTALLER], check=check, capture_output=True, text=True, timeout=60,
                              env={'HOME': home, 'PATH': path})

    def test_registers_a_helper_chrome_can_start(self):
        with tempfile.TemporaryDirectory() as home:
            fake_python(os.path.join(home, APP, PYTHON))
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
        with tempfile.TemporaryDirectory(suffix=' a+b [1] (x)') as home:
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
            fake_python(os.path.join(home, APP, PYTHON))
            os.chmod(os.path.join(home, 'Downloads'), 0o500)
            try:
                done = self.install(home, check=False)
            finally:
                os.chmod(os.path.join(home, 'Downloads'), 0o700)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn('still in Downloads/X Videos', done.stderr)
            self.assertNotIn('are now in', done.stdout)

    def install_over(self, home):
        fake_python(os.path.join(home, APP, PYTHON))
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

    def test_downloads_its_own_python_once(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            fake_python(os.path.join(tools, 'python'))
            with tarfile.open(os.path.join(tools, 'python.tar.gz'), 'w:gz') as tar:
                tar.add(os.path.join(tools, 'python'), 'python')
            program(os.path.join(tools, 'curl'), f'#!/bin/sh\necho "$*" >> {tools}/asked\nwhile [ "$1" != -o ]; do shift; done\ncp {tools}/python.tar.gz "$2"\n')
            program(os.path.join(tools, 'shasum'), f'#!/bin/sh\ncat >> {tools}/sums\n')
            for _ in range(2):
                self.install(home, tools=tools)
            with open(os.path.join(tools, 'asked')) as f:
                asked = f.read().splitlines()
            self.assertEqual(len(asked), 1, asked)
            self.assertIn('https://github.com/astral-sh/python-build-standalone/releases/download/', asked[0])
            with open(os.path.join(tools, 'sums')) as f:
                self.assertRegex(f.read(), r'^[0-9a-f]{64}  ')
            with open(os.path.join(home, APP, PYTHON, 'bin', 'python3.log')) as f:
                updates = f.read().splitlines()
            self.assertEqual(len(updates), 2)  # running it again brings yt-dlp up to date
            self.assertIn('--upgrade', updates[1])
            self.assertEqual([n for n in os.listdir(os.path.join(home, APP)) if 'download' in n or 'tar' in n], [])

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

    def test_a_failed_update_says_so(self):
        with tempfile.TemporaryDirectory() as home:
            fake_python(os.path.join(home, APP, PYTHON))
            program(os.path.join(home, APP, PYTHON, 'bin', 'python3.fail'), '')
            done = self.install(home, check=False)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('internet connection', done.stderr)

    def test_an_older_python_of_ours_is_cleared_away(self):
        with tempfile.TemporaryDirectory() as home:
            fake_python(os.path.join(home, APP, PYTHON))
            fake_python(os.path.join(home, APP, 'python-3.12.0'))
            self.install(home)
            self.assertEqual([n for n in os.listdir(os.path.join(home, APP)) if n.startswith('python-')], [PYTHON])

    def test_other_computers_are_told_it_is_not_for_them_yet(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
            program(os.path.join(tools, 'uname'), '#!/bin/sh\necho MINGW64_NT\n')
            done = self.install(home, check=False, tools=tools)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Mac and Linux', done.stderr)
            self.assertIn('install.ps1', done.stderr)
            self.assertEqual(os.listdir(home), [])


@unittest.skipIf(os.name == 'nt', 'install.sh is for Mac and Linux')
class LinuxInstallTest(unittest.TestCase):
    """Installs as Linux would, wherever the test runs."""

    def setUp(self):
        for name in ('home', 'tools'):
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            setattr(self, name, folder.name)
        fake_python(os.path.join(self.tools, 'python'))
        with tarfile.open(os.path.join(self.tools, 'python.tar.gz'), 'w:gz') as tar:
            tar.add(os.path.join(self.tools, 'python'), 'python')
        self.tool('uname', '[ "$1" = -m ] && echo x86_64 || echo Linux')
        self.tool('shasum', 'cat > /dev/null')
        self.downloader('curl', '-o')

    def tool(self, name, code):
        path = os.path.join(self.tools, name)
        if os.path.lexists(path):
            os.remove(path)
        program(path, f'#!/bin/sh\n{code}\n')

    def downloader(self, name, option):
        self.tool(name, f'echo "$*" >> "{self.tools}/asked"\nwhile [ "$1" != {option} ]; do shift; done\ncp "{self.tools}/python.tar.gz" "$2"')

    def install(self, check=True, **env):
        done = subprocess.run(['/bin/bash', INSTALLER], capture_output=True, text=True, timeout=60,
                              env={'HOME': self.home, 'PATH': self.tools + ':/usr/bin:/bin:/usr/sbin:/sbin', **env})
        self.assertEqual(done.returncode == 0, check, done.stderr)
        return done

    def registered(self):
        return sorted(os.path.relpath(d, self.home) for d, _, names in os.walk(self.home) if 'dev.godofshinobi.xvs.json' in names)

    def put(self, *path):
        os.makedirs(os.path.join(self.home, *path[:-1]), exist_ok=True)
        open(os.path.join(self.home, *path), 'w').close()

    def test_registers_with_chromium_only_where_it_is_used(self):
        chrome, chromium = '.config/google-chrome/NativeMessagingHosts', '.config/chromium/NativeMessagingHosts'
        self.install()
        self.assertEqual(self.registered(), [chrome])
        os.makedirs(os.path.join(self.home, '.config/chromium'))
        self.install()
        self.assertEqual(self.registered(), [chromium, chrome])
        said = []
        for folder in (chrome, chromium):
            with open(os.path.join(self.home, folder, 'dev.godofshinobi.xvs.json')) as f:
                said.append(json.load(f))
        self.assertEqual(said[0], said[1])
        self.assertEqual(said[0]['path'], os.path.join(self.home, '.local/share/tape-deck/run.sh'))

    def test_settings_kept_in_another_folder_are_found(self):
        self.install(XDG_CONFIG_HOME=os.path.join(self.home, 'settings'))
        self.assertEqual(self.registered(), ['settings/google-chrome/NativeMessagingHosts'])

    def test_videos_go_where_this_person_keeps_downloads(self):
        self.put('Downloads', 'X Videos', 'a.mp4')
        self.put('Téléchargements', 'mine.txt')
        self.tool('xdg-user-dir', f'[ "$1" = DOWNLOAD ] && echo "{self.home}/Téléchargements"')
        self.install()
        self.assertEqual(os.listdir(os.path.join(self.home, 'Téléchargements', 'Tape Deck')), ['a.mp4'])

    def test_a_downloads_setting_that_is_switched_off_means_the_usual_folder(self):
        self.put('Downloads', 'X Videos', 'a.mp4')
        self.tool('xdg-user-dir', f'echo "{self.home}"')
        self.install()
        self.assertEqual(os.listdir(os.path.join(self.home, 'Downloads', 'Tape Deck')), ['a.mp4'])

    def only_without(self, *missing):
        """Every usual program except these, for a PATH with nothing else on it."""
        for folder in ('/usr/bin', '/bin', '/usr/sbin', '/sbin'):
            for name in os.listdir(folder):
                if name not in missing and not os.path.lexists(os.path.join(self.tools, name)):
                    os.symlink(os.path.join(folder, name), os.path.join(self.tools, name))
        os.remove(os.path.join(self.tools, 'curl'))

    def test_wget_is_used_where_there_is_no_curl(self):  # as on a new Ubuntu
        self.only_without('curl')
        self.downloader('wget', '-O')
        self.install(PATH=self.tools)
        with open(os.path.join(self.tools, 'asked')) as f:
            self.assertIn('https://github.com/astral-sh/python-build-standalone/releases/download/', f.read())

    def test_a_computer_that_cannot_download_says_what_to_install(self):
        self.only_without('curl', 'wget')
        said = self.install(check=False, PATH=self.tools).stderr
        self.assertIn('sudo apt install curl', said)
        self.assertNotIn('internet connection', said)
        self.assertEqual(os.listdir(self.home), [])

if __name__ == '__main__':
    unittest.main()
