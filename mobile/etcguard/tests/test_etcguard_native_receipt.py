"""QA-only checks for the native initial-boot receipt and mount lifecycle gate."""
import ast
import configparser
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import sys

from etcguard_boot import cmdline_identity
from etcguard_transaction import migrate

ROOT=Path(__file__).resolve().parents[3]
IMAGE="20270101000000"
HASH="a"*64
CMDLINE=(f"usrhash={HASH} root=dissect mount.usr=dissect systemd.image_policy=usr=signed "
         f"systemd.image_filter=usr=tp-{IMAGE}:usr-verity=tp-{IMAGE}-v:usr-verity-sig=tp-{IMAGE}-vs:root=Tuxphone-root:home=Tuxphone-home usrhash=")
MANIFEST={"schema":1,"image":IMAGE,"entries":{},"directories":{},"declared":["/etc/demo.conf"]}

def gate_namespace():
    source=ast.parse((ROOT/"qemu/test.py").read_text())
    gate=next(n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=="check_etcguard_service")
    namespace={"guest_check":Mock(return_value=False),"report":Mock()}
    exec(compile(ast.Module(body=[gate],type_ignores=[]),"<native gate>","exec"),namespace)
    return namespace

def gate_script():
    ns=gate_namespace()
    with patch("builtins.print"),unittest.TestCase().assertRaises(SystemExit):
        ns["check_etcguard_service"](None)
    return ns["guest_check"].call_args.args[1]

class NativeReceiptTests(unittest.TestCase):
    def test_unit_startup_mount_is_not_a_lifecycle_requirement(self):
        config=configparser.ConfigParser(interpolation=None)
        config.read(ROOT/"mobile/etcguard/tuxphone-etcguard.service")
        unit=config["Unit"]
        self.assertNotIn("/boot",unit["RequiresMountsFor"].split())
        self.assertNotIn("boot.mount",unit.get("Requires","").split())
        self.assertIn("boot.mount",unit["Wants"].split())
        self.assertIn("boot.mount",unit["After"].split())
        self.assertEqual(config["Service"]["RemainAfterExit"],"yes")
        self.assertEqual(config["Service"]["PrivateDevices"],"yes")

    def test_shell_gate_rejects_hard_dependency_or_inactive_service(self):
        script=gate_script()
        subprocess.run(["/bin/sh","-n"],input=script,text=True,check=True)
        prefix=script.split("python3 -I -",1)[0]
        stub=r"""
systemctl() {
  case "$*" in
    "is-active --quiet tuxphone-etcguard.service") test "$ACTIVE" = yes ;;
    "show -p Result --value tuxphone-etcguard.service") echo success ;;
    "show -p ExecMainStatus --value tuxphone-etcguard.service") echo 0 ;;
    "show -p Requires --value tuxphone-etcguard.service") echo "$REQUIRES" ;;
    "show -p Wants --value tuxphone-etcguard.service") echo "boot.mount systemd-bootctl.socket" ;;
    "show -p After --value tuxphone-etcguard.service") echo "boot.mount systemd-bootctl.socket" ;;
    *) return 1 ;;
  esac
}
journalctl() { echo 'ETCGUARD_RUNTIME bootstrap-preserve {}'; }
"""
        for active,requires,success in (("yes","usr.mount",True),("yes","usr.mount boot.mount",False),("no","usr.mount",False)):
            r=subprocess.run(["/bin/sh","-c",stub+prefix],env={**os.environ,"ACTIVE":active,"REQUIRES":requires},capture_output=True)
            self.assertEqual(r.returncode==0,success)

    def test_receipt_is_genuine_committed_bootstrap_and_rejects_wrong_state(self):
        script=gate_script().split("python3 -I - <<'PY'\n",1)[1].split("\nPY\n",1)[0]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"root";root.mkdir()
            state_dir=Path(temp)/"state"
            identity=cmdline_identity(CMDLINE)
            result=migrate(root,state_dir,MANIFEST,{},boot={"current":identity,"entries":{IMAGE:HASH}},
                           boot_required=True,uid=os.getuid(),gid=os.getgid())
            self.assertEqual(result,{"status":"bootstrap-preserve","operations":[]})
            self.assertEqual(list(root.iterdir()),[])
            state=json.loads((state_dir/"state.json").read_text())
            class GuestPath:
                def __init__(self,p):self.p=p
                def __truediv__(self,name):return GuestPath(self.p+"/"+name)
                def lstat(self):
                    real=state_dir if self.p=="/var/lib/etcguard" else state_dir/"state.json"
                    s=real.lstat()
                    # CI is unprivileged; the guest runs this root-only check.
                    return SimpleNamespace(st_mode=s.st_mode,st_nlink=s.st_nlink,st_uid=0,st_gid=0)
                def read_text(self):
                    if self.p=="/proc/cmdline":return CMDLINE
                    if self.p=="/usr/share/etcguard/manifest.json":return json.dumps(MANIFEST)
                    if self.p=="/var/lib/etcguard/state.json":return json.dumps(state)
                    raise AssertionError(self.p)
            def check():
                with patch("pathlib.Path",GuestPath),patch.object(sys,"path",list(sys.path)),patch("builtins.print"):
                    exec(compile(script,"<receipt>","exec"),{})
            check()
            for key,value in (("pending",{}),("boot",{"image":IMAGE,"hash":"b"*64}),("baseline",dict(MANIFEST,image="other")),("seen_paths",[])):
                old=state[key]
                state[key]=value
                with self.subTest(key=key),self.assertRaises(AssertionError):check()
                state[key]=old

    def test_failure_surfaces_boot_mount_journal(self):
        ns=gate_namespace()
        with patch("builtins.print"),self.assertRaises(SystemExit):
            ns["check_etcguard_service"](None)
        self.assertEqual(ns["report"].call_count,2)
        self.assertIn("-u boot.mount -u boot.automount",ns["report"].call_args_list[0].args[1])
