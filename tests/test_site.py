"""Builds the website, and runs the installer it offers against stand-ins for the network."""
import json, os, re, shutil, subprocess, sys, tarfile, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_install import APP, PYTHON, ROOT, fake_python, program  # noqa: E402

SITE = os.path.join(ROOT, '_site')
FOLDER = 'Tape Deck for Chrome'


@unittest.skipUnless(shutil.which('node'), 'needs Node')
class SiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(['node', os.path.join(ROOT, 'site', 'build.mjs')], check=True)

    def read(self, *path):
        with open(os.path.join(SITE, *path), encoding='utf-8') as f:
            return f.read()

    def test_the_download_holds_the_extension_and_the_helper_only(self):
        with tarfile.open(os.path.join(SITE, 'tape-deck.tar.gz')) as tar:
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

    def test_the_line_people_copy_is_a_file_we_serve(self):
        line = re.search(r'<code>(curl [^\n]*?)</code>', self.read('index.html'))[1].replace('<wbr>', '')
        self.assertEqual(line, 'curl -fsSL https://tapedeck.godofshinobi.dev/install.sh | bash')
        self.assertTrue(os.path.exists(os.path.join(SITE, 'install.sh')))

    def install(self, home, tools, check=True):
        with open(os.path.join(SITE, 'install.sh'), 'rb') as script:  # the way `curl ... | bash` runs it
            return subprocess.run(['bash'], stdin=script, check=check, capture_output=True, text=True, timeout=60,
                                  env={'HOME': home, 'PATH': f'{tools}:/usr/bin:/bin:/usr/sbin:/sbin'})

    def computer(self, download=os.path.join(SITE, 'tape-deck.tar.gz')):
        home, tools = tempfile.TemporaryDirectory(suffix=' of someone'), tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup); self.addCleanup(tools.cleanup)
        fake_python(os.path.join(home.name, APP, PYTHON))
        program(os.path.join(tools.name, 'curl'), f'#!/bin/sh\necho "$*" >> {tools.name}/asked\nwhile [ "$1" != -o ]; do shift; done\ncp "{download}" "$2"\n')
        for name in ('open', 'xdg-open'):
            program(os.path.join(tools.name, name), f'#!/bin/sh\necho "$*" > {tools.name}/opened\n')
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
            program(os.path.join(folder, 'left-over.js'), '')
        self.install(home, tools)
        self.assertTrue(os.path.exists(os.path.join(folder, 'app.js')))
        self.assertFalse(os.path.exists(os.path.join(folder, 'left-over.js')))
        with open(os.path.join(tools, 'opened')) as f:
            self.assertIn(home, f.read())
        with open(os.path.join(tools, 'asked')) as f:
            self.assertIn('https://tapedeck.godofshinobi.dev/tape-deck.tar.gz', f.read())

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
        program(os.path.join(home, APP, PYTHON, 'bin', 'python3.fail'), '')
        done = self.install(home, tools, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertTrue(os.path.exists(os.path.join(home, FOLDER, 'manifest.json')))

    def test_half_a_download_changes_nothing(self):
        with tempfile.NamedTemporaryFile() as half:
            with open(os.path.join(SITE, 'tape-deck.tar.gz'), 'rb') as f:
                half.write(f.read()[:9000]); half.flush()
            home, tools = self.computer(half.name)
            done = self.install(home, tools, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('run this again', done.stderr)
        self.assertFalse(os.path.exists(os.path.join(home, FOLDER)))


if __name__ == '__main__':
    unittest.main()
