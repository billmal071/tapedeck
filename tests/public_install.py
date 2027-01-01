"""Someone has just run the install line from the website on this computer. Does what it made work?

For GitHub's throwaway computers (.github/workflows/public-install.yml): it uses the real home folder.
"""
import os, sys, tempfile, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)
from tests import real_install, test_install_windows as windows  # noqa: E402


class PublicInstallTest(real_install.RealInstallTest):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(folder.cleanup)
        cls.home = folder.name
        chrome = '~/Library/Application Support/Google/Chrome' if sys.platform == 'darwin' else '~/.config/google-chrome'
        cls.registration = windows.registered() if windows.WINDOWS else os.path.expanduser(chrome + '/NativeMessagingHosts/dev.godofshinobi.tapedeck.json')
        cls.look()

    def test_it_is_the_version_in_this_repository(self):
        def content(*path):
            with open(os.path.join(*path), 'rb') as f:
                return f.read().replace(b'\r\n', b'\n')  # git may change line endings on Windows

        ours = os.path.join(ROOT, 'extension')
        for folder, _, names in os.walk(ours):
            for path in (os.path.relpath(os.path.join(folder, name), ours) for name in names):
                self.assertEqual(content(os.path.expanduser('~/Tape Deck for Chrome'), path), content(ours, path), path)
        self.assertEqual(content(self.runtime, 'tapedeck.py'), content(ROOT, 'helper', 'tapedeck.py'))


if __name__ == '__main__':
    unittest.main()
