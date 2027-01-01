import json, os, shutil, subprocess, sys, tempfile, time, unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from tests import test_install as mac  # noqa: E402


@unittest.skipIf(os.name == 'nt', 'install.sh is for Mac and Linux')
class LinuxInstallTest(unittest.TestCase):
    def setUp(self):
        for name in ('home', 'tools'):
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            setattr(self, name, folder.name)
        mac.InstallTest.network(self, self.tools)
        self.tool('uname', '[ "$1" = -m ] && echo x86_64 || echo Linux')

    def tool(self, name, code):
        path = os.path.join(self.tools, name)
        if os.path.lexists(path):
            os.remove(path)
        mac.program(path, f'#!/bin/sh\n{code}\n')

    def install(self, check=True, **env):
        done = subprocess.run(['/bin/bash', mac.INSTALLER], capture_output=True, text=True, timeout=60,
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
        for name in missing:
            if os.path.lexists(os.path.join(self.tools, name)):
                os.remove(os.path.join(self.tools, name))

    def test_wget_is_used_where_there_is_no_curl(self):
        with open(os.path.join(self.tools, 'curl')) as f:
            curl = f.read()
        self.only_without('curl')
        self.tool('wget', curl.replace(' -o ', ' -O '))
        self.install(PATH=self.tools)
        with open(os.path.join(self.tools, 'asked')) as f:
            self.assertIn('https://github.com/astral-sh/python-build-standalone/releases/download/', f.read())

    def test_a_computer_that_cannot_download_says_what_to_install(self):
        self.only_without('curl', 'wget')
        said = self.install(check=False, PATH=self.tools).stderr
        self.assertIn('sudo apt install curl', said)
        self.assertNotIn('internet connection', said)
        self.assertEqual(os.listdir(self.home), [])

    def test_says_how_much_it_downloads(self):
        self.assertIn('about 120 MB', self.install().stdout)

    SEALED = {'snap/chromium': 'Chromium from the Snap Store', '.var/app/com.google.Chrome': 'Google Chrome from Flathub',
              '.var/app/org.chromium.Chromium': 'Chromium from Flathub'}

    def test_a_browser_that_cannot_start_helpers_is_not_called_ready(self):
        self.only_without('google-chrome', 'google-chrome-stable')
        for folder, name in self.SEALED.items():
            with self.subTest(folder):
                os.makedirs(os.path.join(self.home, folder))
                for _ in range(2):  # the first run makes a folder for Chrome, which is no sign of Chrome
                    said = self.install(PATH=self.tools).stdout
                    self.assertIn(f'{name} cannot start helpers', said)
                    self.assertIn('Google Chrome from google.com/chrome works', said)
                    self.assertNotIn('helper is ready', said)
                shutil.rmtree(os.path.join(self.home, folder))

    def test_it_is_only_a_note_where_another_browser_works(self):
        self.only_without('google-chrome', 'google-chrome-stable')
        os.makedirs(os.path.join(self.home, 'snap/chromium'))
        for sign in ('.config/google-chrome/Local State', '.config/chromium/Local State', 'google-chrome-stable'):
            with self.subTest(sign):
                path = os.path.join(self.home, sign) if '/' in sign else os.path.join(self.tools, sign)
                mac.program(path, '')
                said = self.install(PATH=self.tools).stdout
                self.assertIn('helper is ready', said)
                self.assertIn('Chromium from the Snap Store cannot start helpers', said)
                os.remove(path)
                shutil.rmtree(os.path.join(self.home, '.config'))

    def test_nothing_is_said_about_browsers_that_are_not_there(self):
        self.assertNotIn('cannot start helpers', self.install().stdout)

    def test_a_computer_without_ps_is_no_problem(self):
        self.install()
        app, hours_ago = os.path.join(self.home, '.local/share/tape-deck'), (time.time() - 7200,) * 2
        busy, old = (os.path.join(app, 'runtime-3.12.0.' + n) for n in ('busy José', 'old'))
        for folder in (busy, old):
            mac.program(os.path.join(folder, 'xvs_host.py'), 'import sys; print(1, flush=True); sys.stdin.read()')
            os.utime(folder, hours_ago)
        self.only_without('ps')
        with subprocess.Popen([sys.executable, os.path.join(busy, 'xvs_host.py')], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as running:
            running.stdout.readline()
            self.assertIn('helper is ready', self.install(PATH=self.tools).stdout)
            running.stdin.close()
        self.assertTrue(os.path.exists(busy))
        self.assertEqual(os.path.exists(old), not os.path.isdir('/proc'))  # a Mac has no other way to tell what is running


if __name__ == '__main__':
    unittest.main()
