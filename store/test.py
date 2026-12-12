import unittest
from software import command, parse


class UserStore(unittest.TestCase):
    def test_scope(self):
        for action in ('installed', 'catalog', 'updates', 'install', 'update', 'uninstall'):
            args = command(action, 'org.mozilla.firefox//stable')
            self.assertEqual(args[0], 'flatpak')
            self.assertIn('--user', args)
            self.assertIn('--app', args)
            self.assertNotIn('--system', args)
        self.assertIn('flathub', command('install', 'org.mozilla.firefox//stable'))

    def test_reject(self):
        for ref in ['--system', 'file.deb', 'foo', 'org.a.b//stable;bad', '/tmp/a.flatpak']:
            with self.assertRaises(ValueError):
                command('install', ref)
        with self.assertRaises(ValueError):
            command('upgrade-system', 'org.a.b//stable')

    def test_catalog(self):
        rows = 'org.a.One\tstable\tflathub\tOne\norg.b.Two\tstable\tother\tTwo'
        self.assertEqual(parse(rows), {'org.a.One//stable': ('One', '')})


if __name__ == '__main__':
    unittest.main()
