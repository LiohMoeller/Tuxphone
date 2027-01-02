"""QA-only proof that sparse first boot remains unchanged before fixture seeding."""
import ast
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
import sys

from etcguard_boot import cmdline_identity
from etcguard_manifest import capture
from etcguard_transaction import migrate

ROOT=Path(__file__).resolve().parents[3]
A="20270101000000"; B="20270102000000"; HA="a"*64; HB="b"*64
NAMES=("stock","custom","deleted")

def cmdline(image,digest):
    return (f"usrhash={digest} root=dissect mount.usr=dissect systemd.image_policy=usr=signed "
            f"systemd.image_filter=usr=tp-{image}:usr-verity=tp-{image}-v:usr-verity-sig=tp-{image}-vs:root=Tuxphone-root:home=Tuxphone-home usrhash=")

def seed_function():
    tree=ast.parse((ROOT/"qemu/test.py").read_text())
    node=next(n for n in tree.body if isinstance(n,ast.Assign) and
              any(isinstance(t,ast.Name) and t.id=="ETCGUARD_QA_SEED" for t in n.targets))
    script=ast.literal_eval(node.value).split("python3 -I - <<'PY'\n",1)[1].split("\nPY\n",1)[0]
    parsed=ast.parse(script)
    # Execute exactly the shipped QA function, but do not seed the host.
    assert isinstance(parsed.body[-1],ast.Expr)
    parsed.body.pop()
    ns={}
    with patch.object(sys,"path",list(sys.path)):
        exec(compile(parsed,"<QA seed>","exec"),ns)
    return ns["seed"]

def factory_manifest(factory,image,version):
    target=factory/"etc/tuxphone-etcguard-qa";target.mkdir(parents=True)
    names=NAMES+("new",) if version==2 else NAMES
    rows=[]
    for name in names:
        path=target/name
        data=f"version-{version}-{name}\n".encode()
        path.write_bytes(data);path.chmod(0o644)
        rows.append(f" /etc/tuxphone-etcguard-qa/{name} {hashlib.md5(data,usedforsecurity=False).hexdigest()}")
    status=f"Package: tuxphone-etcguard-qa\nStatus: install ok installed\nVersion: {version}\nConffiles:\n"+"\n".join(rows)+"\n"
    manifest,blobs,_=capture(factory,status,image_id=image,expected_uid=os.getuid(),expected_gid=os.getgid())
    return manifest,blobs

def fixture(root):
    (root/"etc").mkdir()
    (root/"var/lib").mkdir(parents=True)
    (root/"proc").mkdir()
    (root/"proc/cmdline").write_text(cmdline(A,HA))
    manifest,blobs=factory_manifest(root/"usr/share/factory",A,1)
    signed=root/"usr/share/etcguard";(signed/"defaults").mkdir(parents=True)
    (signed/"manifest.json").write_text(json.dumps(manifest))
    for digest,data in blobs.items():(signed/"defaults"/digest).write_bytes(data)
    result=migrate(root,root/"var/lib/etcguard",manifest,blobs,boot={"current":cmdline_identity(cmdline(A,HA)),"entries":{A:HA}},
                   boot_required=True,uid=os.getuid(),gid=os.getgid())
    assert result=={"status":"bootstrap-preserve","operations":[]}
    assert not (root/"etc/tuxphone-etcguard-qa").exists()
    return manifest,blobs

class NativeFixtureTests(unittest.TestCase):
    def test_real_factory_baseline_then_update_rollback_and_return(self):
        seed=seed_function()
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            first,first_blobs=fixture(root)
            seed(root,os.getuid(),os.getgid())
            etc=root/"etc/tuxphone-etcguard-qa"
            self.assertEqual({p.name:p.read_text() for p in etc.iterdir()},{name:f"version-1-{name}\n" for name in NAMES})
            (etc/"custom").write_text("user-custom\n");(etc/"deleted").unlink()
            second,second_blobs=factory_manifest(root/"next-factory",B,2)
            def update(manifest,blobs,image,digest):
                return migrate(root,root/"var/lib/etcguard",manifest,blobs,allow_updates=True,
                    boot={"current":cmdline_identity(cmdline(image,digest)),"entries":{A:HA,B:HB}},
                    boot_required=True,uid=os.getuid(),gid=os.getgid())
            for manifest,blobs,image,digest,version in ((second,second_blobs,B,HB,2),(first,first_blobs,A,HA,1),(second,second_blobs,B,HB,2)):
                update(manifest,blobs,image,digest)
                self.assertEqual((etc/"stock").read_text(),f"version-{version}-stock\n")
                self.assertEqual((etc/"custom").read_text(),"user-custom\n")
                self.assertFalse((etc/"deleted").exists())
                self.assertEqual((etc/"new").read_text(),"version-2-new\n")

    def test_seed_rejects_unexpected_existing_state_or_factory_bytes(self):
        seed=seed_function()
        for problem in ("existing","factory","blob","pending"):
            with self.subTest(problem=problem),TemporaryDirectory() as tmp:
                root=Path(tmp);manifest,_=fixture(root)
                etc=root/"etc/tuxphone-etcguard-qa"
                if problem=="existing":etc.mkdir()
                elif problem=="factory":(root/"usr/share/factory/etc/tuxphone-etcguard-qa/stock").write_text("wrong")
                elif problem=="blob":
                    digest=manifest["entries"]["/etc/tuxphone-etcguard-qa/stock"]["sha256"]
                    (root/"usr/share/etcguard/defaults"/digest).write_text("wrong")
                else:
                    state=root/"var/lib/etcguard/state.json";data=json.loads(state.read_text());data["pending"]={};state.write_text(json.dumps(data))
                with self.assertRaises(AssertionError):seed(root,os.getuid(),os.getgid())
                if problem=="existing":self.assertEqual(list(etc.iterdir()),[])
                else:self.assertFalse(etc.exists())

    def test_real_loopback_feed_requires_both_exact_signed_files(self):
        text=(ROOT/"qemu/test.py").read_text()
        start=text.index("import time, urllib.request\nfrom pathlib import Path\nfeed = Path(")
        end=text.index("'\n                owner()",start)
        script=text[start:end]
        with TemporaryDirectory() as tmp:
            disk=Path(tmp)/"disk";disk.mkdir()
            served=Path(tmp)/"served";served.mkdir()
            for name,data in (("SHA256SUMS",b"manifest"),("SHA256SUMS.gpg",b"signature")):
                (disk/name).write_bytes(data);(served/name).write_bytes(data)
            class Handler(SimpleHTTPRequestHandler):
                def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(served),**kwargs)
                def log_message(self,*args):pass
            with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
                thread=threading.Thread(target=server.serve_forever);thread.start()
                try:
                    candidate=script.replace('Path("/run/tuxphone-feed")',f"Path({str(disk)!r})").replace("127.0.0.1:8080",f"127.0.0.1:{server.server_port}")
                    exec(compile(candidate,"<feed readiness>","exec"),{})
                    (served/"SHA256SUMS.gpg").write_bytes(b"wrong")
                    with self.assertRaises(RuntimeError):exec(compile(candidate,"<feed readiness>","exec"),{})
                finally:
                    server.shutdown();thread.join()


def rollback_functions():
    tree=ast.parse((ROOT/"qemu/test.py").read_text())
    node=next(n for n in tree.body if isinstance(n,ast.Assign) and
              any(isinstance(t,ast.Name) and t.id=="ETCGUARD_QA_SELECT" for t in n.targets))
    script=ast.literal_eval(node.value).split("<<'PY'\n",1)[1].split("\nPY\n",1)[0]
    parsed=ast.parse(script)
    parsed.body=[n for n in parsed.body if isinstance(n,(ast.Import,ast.ImportFrom,ast.FunctionDef))]
    parsed.body.append(next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="rollback_boot_identity"))
    ns={}
    exec(compile(parsed,"<QA rollback>","exec"),ns)
    return ns

class NativeRollbackTests(unittest.TestCase):
    def setUp(self):
        self.ns=rollback_functions()
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.efi=Path(self.tmp.name)
        self.entries=[{"type":"type2","source":"esp","profile":p,
                       "path":f"/boot/EFI/Linux/Tuxphone_{v}_arm64{suffix}.efi",
                       "id":f"Tuxphone_{v}_arm64.efi@{label}",
                       "options":cmdline(v,h)}
                      for v,h,suffix in ((A,HA,""),(B,HB,"+3-1"))
                      for p,label in ((0,"main"),(1,"Debug"))]
        self.put("LoaderInfo","systemd-boot 263")
        self.put("LoaderEntrySelected",f"tuxphone_{B}_arm64.efi")
        self.put("LoaderEntryDefault",f"tuxphone_{B}_arm64.efi")
        self.calls=[]

    def put(self,name,value):
        (self.efi/(name+"-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f")).write_bytes(
            b"\x07\x00\x00\x00"+(value+"\0").encode("utf-16-le"))

    def run_bootctl(self,command,check):
        self.assertTrue(check)
        self.calls.append(command)
        self.put("LoaderEntryOneShot",command[-1])

    def choose(self,run=None):
        return self.ns["choose"](B,A,self.entries,self.efi,run or self.run_bootctl)

    def test_bare_lowercase_primary_not_userspace_named_profile(self):
        result=self.choose()
        self.assertEqual(self.calls,[["bootctl","set-oneshot",f"tuxphone_{A}_arm64.efi"]])
        self.assertEqual(result["oneshot"],f"tuxphone_{A}_arm64.efi")
        self.assertEqual(self.ns["efi_value"](self.efi,"LoaderEntryDefault"),f"tuxphone_{B}_arm64.efi")
        self.assertEqual(self.ns["primary_id"](B,self.entries),f"tuxphone_{B}_arm64.efi")

    def test_wrong_or_missing_profile_rejected(self):
        self.entries=[e for e in self.entries if not (e["profile"]==0 and A in e["path"])]
        with self.assertRaisesRegex(ValueError,"primary UKI"):self.choose()
        self.assertEqual(self.calls,[])

    def test_duplicate_primary_rejected(self):
        self.entries.append(dict(self.entries[0]))
        with self.assertRaisesRegex(ValueError,"primary UKI"):self.choose()
        self.assertEqual(self.calls,[])

    def test_wrong_firmware_id_never_sets_oneshot(self):
        self.put("LoaderEntrySelected",f"tuxphone_{B}_arm64.efi@main")
        with self.assertRaisesRegex(ValueError,"firmware profile-zero"):self.choose()
        self.assertEqual(self.calls,[])

    def test_oneshot_mismatch_or_default_change_denied(self):
        with self.assertRaisesRegex(ValueError,"readback"):
            self.choose(lambda command,check:self.put("LoaderEntryOneShot",command[-1]+"@main"))
        (self.efi/"LoaderEntryOneShot-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f").unlink()
        def incorrect(command,check):
            self.run_bootctl(command,check)
            self.put("LoaderEntryDefault",command[-1])
        with self.assertRaisesRegex(ValueError,"default changed"):self.choose(incorrect)

    def test_boot_identity_rejects_wrong_new_boot_not_stale_agent(self):
        boot=self.ns["rollback_boot_identity"]
        old="11111111-1111-1111-1111-111111111111"
        new="22222222-2222-2222-2222-222222222222"
        self.assertFalse(boot(old,A,old+"\n"+B+"\n"))
        self.assertTrue(boot(old,A,new+"\n"+A+"\n"))
        with self.assertRaisesRegex(SystemExit,"expected"):boot(old,A,new+"\n"+B+"\n")

