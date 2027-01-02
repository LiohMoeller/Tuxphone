import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from conffile_policy import File
from etcguard_transaction import migrate

uid=os.getuid();gid=os.getgid();p='/etc/demo/old.conf';q='/etc/demo/new.conf'
def manifest(image,files,declared=None):
    entries={};blobs={}
    for path,data in files.items():
        h=hashlib.sha256(data).hexdigest();entries[path]={'sha256':h,'mode':0o644,'uid':uid,'gid':gid};blobs[h]=data
    return ({'schema':1,'image':image,'entries':entries,'directories':{'/etc/demo':{'mode':0o755,'uid':uid,'gid':gid}},'declared':sorted(declared or files)},blobs)
class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);(self.root/'etc').mkdir();self.state=self.root/'state';self.a=manifest('a',{p:b'old'});self.b=manifest('b',{p:b'updated',q:b'new'});self.fp=self.root/p[1:];self.fq=self.root/q[1:]
    def run_m(self,m,allow=True,after=None):return migrate(self.root,self.state,*m,allow_updates=allow,uid=uid,gid=gid,after_apply=after)
    def initial(self):self.fp.parent.mkdir();self.fp.write_bytes(b'old');self.fp.chmod(0o644);self.run_m(self.a)
    def test_bootstrap(self):self.assertEqual(self.run_m(self.a)['status'],'bootstrap-preserve');self.assertFalse(self.fp.exists())
    def test_same_version(self):self.initial();self.assertEqual(self.run_m(self.a)['status'],'unchanged')
    def test_same_version_does_not_access_payload(self):
        self.initial();self.assertEqual(self.run_m((self.a[0],{}))["status"],"unchanged")
    def test_update(self):self.initial();self.run_m(self.b);self.assertEqual(self.fp.read_bytes(),b'updated');self.assertEqual(self.fq.read_bytes(),b'new');self.assertEqual(self.run_m(self.b)['status'],'unchanged')
    def test_custom(self):self.initial();self.fp.write_bytes(b'custom');self.run_m(self.b);self.assertEqual(self.fp.read_bytes(),b'custom');self.assertEqual(self.fq.read_bytes(),b'new')
    def test_deliberately_removed(self):self.initial();self.fp.unlink();self.run_m(self.b);self.assertFalse(self.fp.exists());self.assertEqual(self.fq.read_bytes(),b'new')
    def test_legacy_guard(self):self.initial();self.run_m(self.b,False);self.assertEqual(self.fp.read_bytes(),b'old');self.assertEqual(self.fq.read_bytes(),b'new')
    def test_rollback(self):self.initial();self.run_m(self.b);self.run_m(self.a);self.assertEqual(self.fp.read_bytes(),b'old');self.assertEqual(self.fq.read_bytes(),b'new')
    def test_removed_after_returning_version(self):
        self.initial();self.run_m(self.b);self.fq.unlink();self.run_m(self.a);self.run_m(self.b);self.assertFalse(self.fq.exists())
    def test_crash_after_write(self):
        self.initial()
        def crash(path,result):raise RuntimeError('simulated interruption')
        with self.assertRaises(RuntimeError):self.run_m(self.b,after=crash)
        self.run_m(self.b);self.assertEqual(self.fp.read_bytes(),b'updated');self.assertEqual(self.fq.read_bytes(),b'new')
    def test_boot_rollback_after_crash(self):
        self.initial()
        def crash(path,result):
            if path==p:raise RuntimeError('simulated interruption')
        with self.assertRaises(RuntimeError):self.run_m(self.b,after=crash)
        self.assertEqual(self.fp.read_bytes(),b'updated');self.assertEqual(self.run_m(self.a)['status'],'rolled-back-interrupted');self.assertEqual(self.fp.read_bytes(),b'old')
    def test_user_removes_created_file_after_interruption(self):
        self.initial()
        def crash(path,result):
            if path==q:raise RuntimeError('simulated interruption')
        with self.assertRaises(RuntimeError):self.run_m(self.b,after=crash)
        self.fq.unlink();self.run_m(self.b);self.assertFalse(self.fq.exists())
    def test_bad_payload(self):
        self.initial();m,b=self.b;b=dict(b);b.clear()
        with self.assertRaises(ValueError):self.run_m((m,b))
        self.assertEqual(self.fp.read_bytes(),b'old')
    def test_unrelated_pending(self):
        self.initial()
        def crash(path,result):raise RuntimeError('simulated interruption')
        with self.assertRaises(RuntimeError):self.run_m(self.b,after=crash)
        with self.assertRaises(ValueError):self.run_m(manifest('c',{p:b'c'}))
    def test_prior_nonmanaged(self):
        self.run_m(manifest('a',{},[q]));self.run_m(manifest('b',{q:b'new'}));self.assertFalse(self.fq.exists())

class NativeGateTests(unittest.TestCase):
    A='20270101000000';B='20270102000000';C='20270103000000'
    HA='a'*64;HB='b'*64;HC='c'*64
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name);(self.root/'etc/demo').mkdir(parents=True)
        self.state=self.root/'state'
        self.fp=self.root/p[1:];self.fp.write_bytes(b'old');self.fp.chmod(0o644)
        self.a=manifest(self.A,{p:b'old'});self.b=manifest(self.B,{p:b'updated',q:b'new'})
    def run_m(self,m,boot,after=None):
        return migrate(self.root,self.state,*m,boot=boot,boot_required=True,allow_updates=True,
                       uid=uid,gid=gid,after_apply=after)
    def boot(self,slot,other=None):
        hashes={self.A:self.HA,self.B:self.HB,self.C:self.HC}
        entries={slot:hashes[slot]}
        if other:entries[other]=hashes[other]
        return {'current':{'image':slot,'hash':hashes[slot]},'entries':entries}
    def test_verified_old_new_rollback(self):
        self.run_m(self.a,self.boot(self.A))
        self.run_m(self.b,self.boot(self.B,self.A))
        self.assertEqual(self.fp.read_bytes(),b'updated')
        self.assertEqual(self.run_m(self.b,self.boot(self.B,self.A))['status'],'unchanged')
        self.run_m(self.a,self.boot(self.A,self.B))
        self.assertEqual(self.fp.read_bytes(),b'old')
    def test_legacy_rollback_entry(self):
        self.run_m(self.a,self.boot(self.A))
        self.run_m(self.b,self.boot(self.B,self.C))
        self.assertEqual(self.fp.read_bytes(),b'old')
    def test_unobserved_previous_slot(self):
        self.run_m(self.a,None)
        self.run_m(self.b,self.boot(self.B,self.A))
        self.assertEqual(self.fp.read_bytes(),b'old')
    def test_same_version_adopts_verified_identity(self):
        self.run_m(self.a,None)
        self.assertEqual(self.run_m((self.a[0],{}),self.boot(self.A))['status'],'unchanged')
        self.run_m(self.b,self.boot(self.B,self.A))
        self.assertEqual(self.fp.read_bytes(),b'updated')
    def test_interrupted_rollback_requires_actual_pair(self):
        self.run_m(self.a,self.boot(self.A))
        def crash(path,result):
            if path==p:raise RuntimeError('simulated interruption')
        with self.assertRaises(RuntimeError): self.run_m(self.b,self.boot(self.B,self.A),crash)
        self.assertEqual(self.fp.read_bytes(),b'updated')
        with self.assertRaises(ValueError): self.run_m(self.a,self.boot(self.A,self.C))
        self.assertEqual(self.fp.read_bytes(),b'updated')
        self.assertEqual(self.run_m(self.a,self.boot(self.A,self.B))['status'],'rolled-back-interrupted')
        self.assertEqual(self.fp.read_bytes(),b'old')
    def test_changed_target_hash_during_resume(self):
        self.run_m(self.a,self.boot(self.A))
        def crash(path,result):raise RuntimeError('simulated interruption')
        with self.assertRaises(RuntimeError):self.run_m(self.b,self.boot(self.B,self.A),crash)
        altered=self.boot(self.B,self.A)
        altered['current']['hash']='d'*64;altered['entries'][self.B]='d'*64
        with self.assertRaises(ValueError):self.run_m(self.b,altered)
if __name__=='__main__':unittest.main()
