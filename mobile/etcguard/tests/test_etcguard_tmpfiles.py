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
            m,b,i=capture(factory,status,image_id='20270101000000',expected_uid=os.getuid(),expected_gid=os.getgid(),managed=ManagedPaths('L? /etc/demo/linked'))
            self.assertEqual(set(m['entries']),{paths[1]})
            self.assertEqual(set(m['declared']),set(paths))
            self.assertEqual(i[0]['classification'],'tmpfiles-managed')
    def test_dynamic(self):self.assertTrue(ManagedPaths('L /etc/%H/thing')('/etc/any/thing'))
