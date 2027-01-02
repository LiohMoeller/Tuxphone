import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from etcguard_manifest import capture, conffiles, protected

def status(path, data, extra=''):
    digest=hashlib.md5(data,usedforsecurity=False).hexdigest()
    return f'Package: demo\nStatus: install ok installed\nVersion: 1.0\nConffiles:\n {path} {digest}{extra}\n'

class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name);(self.root/'etc/demo').mkdir(parents=True)
        self.path='/etc/demo/example.conf';self.file=self.root/self.path[1:];self.file.write_bytes(b'hello\n');self.file.chmod(0o644)
    def capture(self,text): return capture(self.root,text,image_id='20270101',expected_uid=os.getuid(),expected_gid=os.getgid())
    def test_pristine(self):
        m,b,i=self.capture(status(self.path,b'hello\n'));self.assertIn(self.path,m['entries']);self.assertEqual(next(iter(b.values())),b'hello\n');self.assertEqual(i[0]['classification'],'pristine-default')
    def test_customized(self): self.assertEqual(self.capture(status(self.path,b'wrong'))[2][0]['classification'],'build-customized')
    def test_obsolete(self): self.assertEqual(self.capture(status(self.path,b'hello\n',' obsolete'))[2][0]['classification'],'obsolete')
    def test_missing(self): self.file.unlink();self.assertEqual(self.capture(status(self.path,b'hello\n'))[2][0]['classification'],'missing-in-image')
    def test_symlink(self): self.file.unlink();self.file.symlink_to('/etc/passwd');self.assertEqual(self.capture(status(self.path,b'hello\n'))[2][0]['classification'],'nonregular-or-unreadable')
    def test_parent_symlink(self): (self.root/'etc/alias').symlink_to('demo');self.assertEqual(self.capture(status('/etc/alias/example.conf',b'hello\n'))[2][0]['classification'],'nonregular-or-unreadable')
    def test_protected(self):
        for p in ['/etc/ssh/sshd_config','/etc/passwd','/etc/demo/private.key','/etc/systemd/system/a.service','/etc/NetworkManager/system-connections/x']:
            self.assertTrue(protected(p));self.assertEqual(self.capture(status(p,b'x'))[2][0]['classification'],'protected')
    def test_restricted(self): self.file.chmod(0o600);self.assertEqual(self.capture(status(self.path,b'hello\n'))[2][0]['classification'],'restricted-metadata')
    def test_empty(self): self.file.write_bytes(b'');self.assertIn(self.path,self.capture(status(self.path,b''))[0]['entries'])
    def test_binary(self): self.file.write_bytes(b'x\x00');self.assertEqual(self.capture(status(self.path,b'x\x00'))[2][0]['classification'],'nontext')
    def test_path_spaces(self): self.assertEqual(conffiles(status('/etc/a b',b'abc'))[0][2],'/etc/a b')
    def test_dpkg_remove_on_upgrade_newconffile(self):
        # Reproduced using real dpkg --root with the exact hplip 3.26.4
        # conffiles declaration. Even an existing file is never a default.
        text=f'Package: hplip\nStatus: install ok installed\nVersion: 3.26.4+dfsg0-4\nConffiles:\n {self.path} newconffile remove-on-upgrade\n'
        m,b,i=self.capture(text)
        self.assertEqual(i[0]['classification'],'remove-on-upgrade')
        self.assertIn(self.path,m['declared']);self.assertNotIn(self.path,m['entries']);self.assertEqual(b,{})
    def test_remove_on_upgrade_valid_digest_and_obsolete(self):
        for flags in (' remove-on-upgrade',' obsolete remove-on-upgrade'):
            m,b,i=self.capture(status(self.path,b'hello\n',flags))
            self.assertEqual(i[0]['classification'],'remove-on-upgrade')
            self.assertIn(self.path,m['declared']);self.assertFalse(m['entries']);self.assertFalse(b)
    def test_unknown_hash_never_restored(self):
        text=f'Package: demo\nStatus: install ok installed\nVersion: 1\nConffiles:\n {self.path} newconffile\n'
        m,b,i=self.capture(text)
        self.assertEqual(i[0]['classification'],'unknown-hash')
        self.assertIn(self.path,m['declared']);self.assertFalse(m['entries']);self.assertFalse(b)
    def test_unknown_flag_rejected(self):
        with self.assertRaises(ValueError): self.capture(status(self.path,b'hello\n',' future-flag'))
    def test_invalid(self):
        with self.assertRaises(ValueError): self.capture('Package: x\nStatus: install ok installed\nVersion: 1\nConffiles:\n /etc/x invalid\n')

if __name__=='__main__': unittest.main()
