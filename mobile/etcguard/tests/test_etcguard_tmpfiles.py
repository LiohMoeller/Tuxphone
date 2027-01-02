import unittest, tempfile, hashlib, os
from pathlib import Path
from etcguard_tmpfiles import ManagedPaths
from etcguard_manifest import capture
class TmpfilesTests(unittest.TestCase):
    def test_links_and_descendants(self):
        m=ManagedPaths('L /etc/avahi/avahi-daemon.conf\nL? /etc/cups\nL+ /etc/foo\nd /var/lib/x 0755\nL /etc/test/*.conf\n')
        for path in ('/etc/avahi/avahi-daemon.conf','/etc/cups/cupsd.conf','/etc/foo','/etc/test/a.conf'):
            self.assertTrue(m(path),path)
        self.assertFalse(m('/etc/cups-other.conf'))
        self.assertFalse(m('/etc/test/a.txt'))
    def test_factory_metadata_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            factory=Path(tmp);(factory/'etc/demo').mkdir(parents=True)
            paths=['/etc/demo/linked','/etc/demo/new']
            for p in paths:(factory/p[1:]).write_text('default')
            h=hashlib.md5(b'default',usedforsecurity=False).hexdigest()
            status='Package: demo\nStatus: install ok installed\nVersion: 1\nConffiles:\n'+''.join(f' {p} {h}\n' for p in paths)
            m,b,i=capture(factory,status,image_id='20270101000000',expected_uid=os.getuid(),expected_gid=os.getgid(),managed=ManagedPaths('d /run/varlink/registry/\nx /run/user/*/kio-fuse-*/\nR! /.#machine.*\nL? /etc/demo/linked'))
            self.assertEqual(set(m['entries']),{paths[1]})
            self.assertEqual(set(m['declared']),set(paths))
            self.assertEqual(i[0]['classification'],'tmpfiles-managed')
    def test_dynamic(self):self.assertTrue(ManagedPaths('L /etc/%H/thing')('/etc/any/thing'))
    def test_exact_native_unrelated_rules(self):
        rules=('d /run/varlink/registry/','x /run/user/*/kio-fuse-*/','R! /.#machine.*')
        for rule in rules:
            with self.subTest(rule=rule):
                m=ManagedPaths(rule)
                self.assertFalse(m.all)
                self.assertFalse(m('/etc/demo/default'))
        combined=ManagedPaths('\n'.join(rules)+'\nL? /etc/cups/\n')
        self.assertFalse(combined.all)
        self.assertTrue(combined('/etc/cups/cupsd.conf'))
        self.assertFalse(combined('/etc/demo/default'))
    def test_overlapping_or_ambiguous_root_patterns_fail_closed(self):
        rules=('R! /*/file','R! /e*/file','R! /etc*','R! /?tc',
               'R! /[e]tc','R! /e[tx]c','R! /%H/foo','R! /{etc,run}','R! /',
               'R! /run/../etc','R! /run//etc','R! /run/./etc',
               'R! %t/../etc','R! /\\\\x65tc','R! relative/path')
        for rule in rules:
            with self.subTest(rule=rule):
                m=ManagedPaths(rule)
                self.assertTrue(m('/etc/demo/default'))
    def test_etc_globs_and_directory_rules_remain_excluded(self):
        m=ManagedPaths('C /etc/demo/\nL /etc/test/*.conf/\nR! /etc/%H/thing')
        self.assertTrue(m('/etc/demo/deep/default'))
        self.assertTrue(m('/etc/test/a.conf/child'))
        self.assertTrue(m('/etc/unknown/default'))
        self.assertTrue(ManagedPaths('C /etc/ ')('/etc/foo'))
        d=ManagedPaths('L /etc/test/*.conf/\nL /etc/cups/\nR! /etc-other*')
        self.assertFalse(d('/etc/test/a.txt'))
        self.assertTrue(d('/etc/test/a.conf/child'))
        self.assertTrue(d('/etc/cups/cupsd.conf'))
        self.assertFalse(d('/etc/cups-other/default'))
