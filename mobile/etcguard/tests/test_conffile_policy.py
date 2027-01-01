import hashlib
import unittest
from conffile_policy import Decision,File,Live,plan

p='/etc/example/example.conf'
old=File(hashlib.sha256(b'old').hexdigest(),0o644)
new=File(hashlib.sha256(b'new').hexdigest(),0o644)
custom=File(hashlib.sha256(b'custom').hexdigest(),0o644)
empty=File(hashlib.sha256(b'').hexdigest(),0o644)

class PolicyTests(unittest.TestCase):
    def action(self,previous,live,allow=True):
        return plan(previous,{p:new},{p:live},allow_updates=allow)[0].action
    def test_new_file(self): self.assertEqual(self.action({},Live('absent')),'create')
    def test_existing_file(self): self.assertEqual(self.action({},Live('regular',custom)),'preserve')
    def test_unknown_baseline(self): self.assertEqual(self.action(None,Live('absent')),'preserve')
    def test_unchanged_old(self): self.assertEqual(self.action({p:old},Live('regular',old)),'replace')
    def test_guard_rollback_legacy(self): self.assertEqual(self.action({p:old},Live('regular',old),False),'preserve')
    def test_idempotent(self): self.assertEqual(self.action({p:old},Live('regular',new)),'preserve')
    def test_modified(self): self.assertEqual(self.action({p:old},Live('regular',custom)),'preserve')
    def test_custom_empty(self): self.assertEqual(self.action({p:old},Live('regular',empty)),'preserve')
    def test_removed(self): self.assertEqual(self.action({p:old},Live('absent')),'preserve')
    def test_permissions(self): self.assertEqual(self.action({p:old},Live('regular',File(old.sha256,0o600))),'preserve')
    def test_symlink_or_nonregular(self): self.assertEqual(self.action({},Live('blocked')),'preserve')
    def test_rollback(self): self.assertEqual(plan({p:new},{p:old},{p:Live('regular',new)},allow_updates=True)[0].action,'replace')
    def test_removed_package(self): self.assertEqual(plan({p:old},{},{},allow_updates=True),[])
    def test_path_escape(self):
        for bad in ['etc/file','/etc/../tmp/file','/etc//file','/usr/file','/etc/./file','/etc/']:
            with self.subTest(bad=bad),self.assertRaises(ValueError): plan({}, {bad:new}, {bad:Live('absent')}, allow_updates=True)
    def test_prior_nonmanaged_declared(self): self.assertEqual(plan({}, {p:new}, {p:Live("absent")}, allow_updates=True,previous_declared={p})[0].action,"preserve")
    def test_missing_observation(self):
        with self.assertRaises(ValueError): plan({},{p:new},{},allow_updates=True)

if __name__=='__main__': unittest.main()
