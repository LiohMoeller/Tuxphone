import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from etcguard_apply import apply,observe
from conffile_policy import File,Live

uid=os.getuid();gid=os.getgid()
def file(data,mode=0o644):return File(hashlib.sha256(data).hexdigest(),mode,uid,gid)
a,b,c=b'old',b'new',b'user'
old,new=file(a),file(b)
p='/etc/example/example.conf'
d={'/etc/example':{'mode':0o755,'uid':uid,'gid':gid}}
class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name);(self.root/'etc').mkdir();self.path=self.root/p[1:]
    def write(self,data,mode=0o644):
        self.path.parent.mkdir(exist_ok=True);self.path.write_bytes(data);self.path.chmod(mode)
    def apply(self,action,previous=None,newfile=new,data=b,dirs=d):return apply(self.root,p,action,previous,newfile,data,dirs,uid=uid,gid=gid)
    def test_new_directory(self):self.assertEqual(self.apply('create'),'applied');self.assertEqual(self.path.read_bytes(),b)
    def test_restrictive_umask(self):
        mask=os.umask(0o077)
        try:self.assertEqual(self.apply("create"),"applied")
        finally:os.umask(mask)
        self.assertEqual(self.path.parent.stat().st_mode&0o777,0o755);self.assertEqual(self.path.stat().st_mode&0o777,0o644)
    def test_idempotent(self):self.apply('create');self.assertEqual(self.apply('create'),'already-current')
    def test_preserve_existing(self):self.write(c);self.assertEqual(self.apply('create'),'preserved');self.assertEqual(self.path.read_bytes(),c)
    def test_replace_unchanged(self):self.write(a);self.assertEqual(self.apply('replace',old),'applied');self.assertEqual(self.path.read_bytes(),b)
    def test_preserve_modified(self):self.write(c);self.assertEqual(self.apply('replace',old),'preserved');self.assertEqual(self.path.read_bytes(),c)
    def test_preserve_empty(self):self.write(b'');self.assertEqual(self.apply('replace',old),'preserved');self.assertEqual(self.path.read_bytes(),b'')
    def test_preserve_absent(self):self.assertEqual(self.apply('replace',old),'preserved');self.assertFalse(self.path.exists())
    def test_preserve_mode(self):self.write(a,0o600);self.assertEqual(self.apply('replace',old),'preserved');self.assertEqual(self.path.stat().st_mode&0o777,0o600)
    def test_block_symlink(self):self.path.parent.mkdir();target=self.root/'target';target.write_bytes(a);self.path.symlink_to(target);self.assertEqual(self.apply('replace',old),'preserved');self.assertEqual(target.read_bytes(),a)
    def test_block_parent_symlink(self):target=self.root/'other';target.mkdir();self.path.parent.symlink_to(target);self.assertEqual(self.apply('create'),'preserved');self.assertFalse((target/'example.conf').exists())
    def test_block_writable_parent(self):self.path.parent.mkdir();self.path.parent.chmod(0o777);self.assertEqual(self.apply('create'),'preserved');self.assertFalse(self.path.exists())
    def test_no_unapproved_directory(self):self.assertEqual(self.apply('create',dirs={}),'preserved');self.assertFalse(self.path.parent.exists())
    def test_verify_payload(self):
        with self.assertRaises(ValueError):self.apply('create',data=b'wrong')
        self.assertFalse(self.path.parent.exists())
    def test_rollback_file(self):self.write(b);self.assertEqual(self.apply('replace',new,old,a),'applied');self.assertEqual(self.path.read_bytes(),a)
    def test_observe(self):self.assertEqual(observe(self.root,p,uid=uid,gid=gid),Live('absent'));self.write(a);self.assertEqual(observe(self.root,p,uid=uid,gid=gid),Live('regular',old))
    def test_hardlink(self):self.write(a);os.link(self.path,self.root/'other');self.assertEqual(self.apply('replace',old),'preserved');self.assertEqual((self.root/'other').read_bytes(),a)
if __name__=='__main__':unittest.main()
