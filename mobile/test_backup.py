"""Test native Restic storage without touching actual user files or credentials."""
import importlib.util
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import time
import urllib.request
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("backupctl", Path(__file__).resolve().parent / "backupctl.py")
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)

class Backend(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name).resolve()
        self.home = root / "home"
        self.home.mkdir()
        env=patch.dict(os.environ,{"HOME":str(self.home),"XDG_CACHE_HOME":str(self.home/".cache")})
        env.start();self.addCleanup(env.stop)
        self.repo = root / "repo"
        self.repo.mkdir()
        for obj, val in {"HOME":self.home, "ROOT":self.home/".config/tuxos-backup", "RECOVERY":self.home/"TuxOS-Recovered",
                         "RCLONE":os.environ.get("TEST_RCLONE",b.RCLONE)}.items():
            p = patch.object(b,obj,val); p.start(); self.addCleanup(p.stop)
        p=patch.object(b,"public_status",return_value={"configured":True}); p.start();self.addCleanup(p.stop)

    def test_paths(self):
        self.assertEqual(b.dav_url("https://cloud.example.org/install","a b"),"https://cloud.example.org/install/remote.php/dav/files/a%20b/")
        for url in ("http://example.org","https://u:p@example.org","https://example.org/?q=1","https://example.org/remote.php/dav/files/x"):
            with self.assertRaises(b.Error): b.dav_url(url,"user")
        for bad in ("/a/../b","relative","/a//b","/a/","/a\x00b"):
            with self.assertRaises(b.Error): b.snapshot_path(bad)
        for bad in ("/",str(self.home),str(self.home.parent)):
            with self.assertRaises(b.Error): b.configure_data({"kind":"local","local":bad,"password":"disposable-test-only"})

    def test_mode_and_secrets(self):
        b.write("config.json",{"password":"disposable-test-only"})
        self.assertEqual(b.ROOT.stat().st_mode & 0o777,0o700)
        self.assertEqual((b.ROOT/"config.json").stat().st_mode & 0o777,0o600)
        with b.lock():
            with self.assertRaisesRegex(b.Error,"busy"): b.lock()
        self.assertEqual(b.pattern("/a[*?]"),r"/a\[\*\?\]")

    def test_webdav_config(self):
        if not shutil.which(b.RCLONE): self.skipTest("rclone not installed")
        config=b.configure_data({"kind":"nextcloud","server":"https://example.org/cloud","username":"test user","token":"disposable-token","folder":"TuxOS-Backup","password":"disposable-test-only"})
        self.assertNotEqual(config["token"],"disposable-token")
        repo,env=b.repo_environment(config)
        self.assertEqual(repo,"rclone:tuxos:TuxOS-Backup")
        self.assertEqual(env["RCLONE_CONFIG_TUXOS_URL"],"https://example.org/cloud/remote.php/dav/files/test%20user/")
        self.assertEqual(env["RCLONE_CONFIG_TUXOS_VENDOR"],"other")
        self.assertNotIn("disposable-token",str(env))

    def test_restore_tree_selection(self):
        import re, subprocess
        mode=os.environ.get("TUXPHONE_RESTORE_TREE_TEST","optional")
        self.assertIn(mode,("optional","require","skip"))
        if mode=="skip":
            self.skipTest("Restore tree JavaScript already required on CI host")
        node=shutil.which("node")
        if not node:
            if mode=="require":
                self.fail("Node.js is required for the CI restore tree test")
            self.skipTest("Node.js not installed")
        qml=(Path(__file__).resolve().parent/"backup-kcm/ui/main.qml").read_text()
        methods=[]
        for name in ("ancestor","ruleFor","stateFor","setSelection","cacheListing","visibleRows","syncRows","selectedFrontier"):
            match=re.search(r"^    function "+name+r"\(.*?^    }",qml,re.M|re.S)
            self.assertIsNotNone(match,name)
            methods.append(match.group(0))
        script="""
const assert=require("node:assert/strict")
const Qt={Unchecked:0,PartiallyChecked:1,Checked:2}
const backupRoot="/home/user", reinstall={checked:false}
let selectionRules={[backupRoot]:true}, showHidden=false
let treeChildren={
 [backupRoot]:[{path:backupRoot+"/Documents",name:"Documents",directory:true},{path:backupRoot+"/Pictures",name:"Pictures",directory:true},{path:backupRoot+"/.config",name:".config",directory:true}],
 [backupRoot+"/Documents"]:[{path:backupRoot+"/Documents/a",name:"a",directory:false},{path:backupRoot+"/Documents/b",name:"b",directory:false}],
}
let expandedPaths={[backupRoot+"/Documents"]:true}
let displayedRows=[]
const entries=[], mutations=[]
const fileRows={get count(){return entries.length},get(i){return entries[i]},
 insert(i,v){entries.splice(i,0,v); mutations.push(["insert",i,v.entryName])},
 remove(i,n){entries.splice(i,n); mutations.push(["remove",i,n])}}
"""+"\n".join(methods)+"""
// A native QVariant sequence can refer to the changing backend response.
const savedChildren=treeChildren
const savedExpanded=expandedPaths
treeChildren={}; expandedPaths={}
let live=[{path:backupRoot+"/Documents",name:"Documents",directory:true},{path:backupRoot+"/Pictures",name:"Pictures",directory:true}]
cacheListing(backupRoot,live)
live[0].path=backupRoot+"/Documents/a"; live[0].name="a"; live[0].directory=false
live.splice(1)
cacheListing(backupRoot+"/Documents",live)
assert.deepEqual(visibleRows(backupRoot,0).map(row=>[row.name,row.depth]),[["Documents",0],["a",1],["Pictures",0]])
treeChildren=savedChildren; expandedPaths=savedExpanded
assert.equal(stateFor(backupRoot),Qt.Checked)
assert.equal(visibleRows(backupRoot,0).length,4)
expandedPaths={}
displayedRows=visibleRows(backupRoot,0); syncRows()
assert.deepEqual(entries.map(row=>row.entryName),["Documents","Pictures"])
mutations.length=0
expandedPaths={[backupRoot+"/Documents"]:true}
displayedRows=visibleRows(backupRoot,0); syncRows()
assert.deepEqual(entries.map(row=>row.entryName),["Documents","a","b","Pictures"])
assert.deepEqual(mutations,[["insert",1,"a"],["insert",2,"b"]])
mutations.length=0
expandedPaths={}
displayedRows=visibleRows(backupRoot,0); syncRows()
assert.deepEqual(entries.map(row=>row.entryName),["Documents","Pictures"])
assert.deepEqual(mutations,[["remove",1,2]])
expandedPaths={[backupRoot+"/Documents"]:true}
setSelection(backupRoot+"/Documents/a",false)
assert.equal(stateFor(backupRoot),Qt.PartiallyChecked)
assert.equal(stateFor(backupRoot+"/Documents"),Qt.PartiallyChecked)
assert.deepEqual(selectedFrontier(backupRoot),[backupRoot+"/Documents/b",backupRoot+"/Pictures",backupRoot+"/.config"])
setSelection(backupRoot,false)
assert.equal(stateFor(backupRoot),Qt.Unchecked)
assert.deepEqual(selectedFrontier(backupRoot),[])
setSelection(backupRoot+"/Documents",true)
assert.equal(stateFor(backupRoot),Qt.PartiallyChecked)
assert.deepEqual(selectedFrontier(backupRoot),[backupRoot+"/Documents"])
setSelection(backupRoot,true)
assert.equal(stateFor(backupRoot),Qt.Checked)
assert.deepEqual(selectedFrontier(backupRoot),[backupRoot])
setSelection(backupRoot+"/Documents",false)
setSelection(backupRoot+"/Documents/a",true)
assert.deepEqual(selectedFrontier(backupRoot),[backupRoot+"/Documents/a",backupRoot+"/Pictures",backupRoot+"/.config"])
"""
        subprocess.run([node,"-e",script],check=True)

    def test_selected_restore_arguments(self):
        fake_id="a"*64
        with patch.object(b,"require_config",return_value={}),patch.object(b,"restic") as restic:
            result=b.restore({"id":fake_id,"paths":["/home/user/Documents/a [*?].txt","/home/user/Pictures","/home/user/Pictures"]})
            args=restic.call_args.args[1:]
            self.assertIn("--verify",args)
            self.assertIn("--overwrite",args)
            self.assertIn("never",args)
            self.assertIn("--include="+b.pattern("/home/user/Documents/a [*?].txt"),args)
            self.assertEqual(args.count("--include=/home/user/Pictures"),1)
            self.assertTrue(Path(result["target"]).is_dir())
            for data in ({"paths":[]},{"paths":["/"]},{"paths":["/home/../etc"]},{"paths":["/home/user"],"path":"/"},{"paths":["/home/user"],"installApps":True},{"paths":"bad"}):
                with self.assertRaisesRegex(b.Error,"invalid"):
                    b.restore(dict(data,id=fake_id))

    def test_real_roundtrip(self):
        restic=os.environ.get("TEST_RESTIC") or shutil.which(b.RESTIC)
        if not restic: self.skipTest("restic not installed")
        with patch.object(b,"RESTIC",restic),patch.object(b,"set_schedule"):
            data={"kind":"local","mode":"new","local":str(self.repo),"password":"disposable-test-only","excludeDownloads":True}
            b.configure(data)
            downloaded=self.home/"Downloads/large.iso"
            downloaded.parent.mkdir()
            downloaded.write_text("excluded download")
            binary=self.home/".local/share/flatpak/app/org.example.App/binary"
            binary.parent.mkdir(parents=True)
            binary.write_text("excluded program")
            appdata=self.home/".var/app/org.example.App/data/settings"
            appdata.parent.mkdir(parents=True)
            appdata.write_text("personal app data")
            sample={"ref":"app/org.example.App/"+__import__("platform").machine()+"/stable","remote":"flathub","url":"https://dl.flathub.org/repo"}
            manifest=patch.object(b,"flatpak_inventory",return_value=[sample])
            manifest.start(); self.addCleanup(manifest.stop)
            dl=patch.object(b,"download_folder",return_value=downloaded.parent)
            dl.start(); self.addCleanup(dl.stop)
            f=self.home/"Documents/example [*?].txt"
            f.parent.mkdir()
            f.write_text("first version")
            (self.home/".cache").mkdir(exist_ok=True)
            (self.home/".cache"/"not-backed-up").write_text("excluded")
            b.save_backup()
            original=b.snapshots()["snapshots"][0]["id"]
            f.write_text("second version")
            b.save_backup()
            self.assertEqual(len(b.snapshots()["snapshots"]),2)
            entries=b.listing({"id":original,"path":str(f.parent)})["entries"]
            self.assertEqual(entries,[{"path":str(f),"name":f.name,"directory":False}])
            result=b.restore({"id":original,"path":str(f)})
            restored=Path(result["target"])/str(f).lstrip("/")
            self.assertEqual(restored.read_text(),"first version")
            self.assertEqual(f.read_text(),"second version")
            selected=Path(b.restore({"id":original,"paths":[str(f),str(appdata)]})["target"])
            self.assertEqual((selected/str(f).lstrip("/")).read_text(),"first version")
            self.assertEqual((selected/str(appdata).lstrip("/")).read_text(),"personal app data")
            self.assertFalse((selected/str(downloaded).lstrip("/")).exists())
            whole=Path(b.restore({"id":original,"path":"/"})["target"])
            self.assertEqual((whole/str(f).lstrip("/")).read_text(),"first version")
            self.assertFalse((whole/str(b.ROOT).lstrip("/")).exists())
            self.assertFalse((whole/str(self.home/".cache").lstrip("/")).exists())
            self.assertFalse((whole/str(downloaded).lstrip("/")).exists())
            self.assertFalse((whole/str(binary).lstrip("/")).exists())
            self.assertEqual((whole/str(appdata).lstrip("/")).read_text(),"personal app data")
            self.assertEqual(b.snapshot_apps(b.require_config(),original),[sample])
            with patch.object(b,"reinstall_apps",return_value={"appsInstalled":1}) as reinstall:
                out=b.restore({"id":original,"path":"/","installApps":True})
                self.assertEqual(out["appsInstalled"],1)
                reinstall.assert_called_once_with([sample])
            with self.assertRaisesRegex(b.Error,"invalid"):
                b.restore({"id":original,"path":str(f),"installApps":True})
            self.assertNotEqual(whole,Path(result["target"]))
            b.configure(dict(data,mode="existing"))
            self.assertEqual(len(b.snapshots()["snapshots"]),2)
            with self.assertRaises(b.Error):
                b.configure(dict(data,mode="existing",password="wrong-test-password"))
            self.assertEqual(len(b.snapshots()["snapshots"]),2)

    @unittest.skipUnless(os.environ.get("TUXOS_TEST_WEBDAV"), "TLS WebDAV integration enabled in CI")
    def test_webdav_roundtrip(self):
        restic=os.environ.get("TEST_RESTIC") or shutil.which(b.RESTIC)
        self.assertTrue(restic and shutil.which(b.RCLONE))
        # Exercise the phone's actual Nextcloud-only runtime policy, not just
        # the desktop-compatible helper defaults used by the local tests.
        for obj, value in {"PHONE":True,"PRODUCT":"Tuxphone","PREFIX":"tuxphone-backup",
                           "TAG":"tuxphone-home","ROOT":self.home/".config/tuxphone-backup",
                           "RECOVERY":self.home/"Tuxphone-Recovered"}.items():
            override=patch.object(b,obj,value)
            override.start();self.addCleanup(override.stop)
        server_root=self.repo/"remote.php/dav/files/test"
        server_root.mkdir(parents=True)
        key=self.repo.parent/"localhost.key"
        cert=self.repo.parent/"localhost.crt"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes",
                        "-keyout",str(key),"-out",str(cert),"-days","1",
                        "-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost,IP:127.0.0.1"],
                       check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        log=self.repo.parent/"test-webdav.log"
        logfile=log.open("w")
        self.addCleanup(logfile.close)
        server=subprocess.Popen([b.RCLONE,"serve","webdav",str(self.repo),"--addr",f"127.0.0.1:{port}",
                                 "--cert",str(cert),"--key",str(key),"--user","test","--pass","disposable-webdav-token","-vv"],
                                stdout=logfile,stderr=logfile)
        def stop():
            server.terminate()
            server.wait(timeout=15)
        self.addCleanup(stop)
        url=f"https://127.0.0.1:{port}"
        context=ssl.create_default_context(cafile=str(cert))
        for _ in range(50):
            try:
                urllib.request.urlopen(url,context=context,timeout=1)
                break
            except urllib.error.HTTPError as exc:
                if exc.code==401: break
                raise
            except OSError: time.sleep(.1)
        else: self.fail("Disposable TLS WebDAV server did not start")
        with patch.object(b,"RESTIC",restic),patch.object(b,"unmetered",return_value=True),patch.dict(os.environ,{"SSL_CERT_FILE":str(cert),"CURL_CA_BUNDLE":str(cert),"NO_PROXY":"127.0.0.1,localhost","no_proxy":"127.0.0.1,localhost","PATH":str(Path(b.RCLONE).parent)+":"+os.environ["PATH"]}):
            data={"kind":"nextcloud","server":url,"username":"test","token":"disposable-webdav-token",
                  "folder":"Tuxphone-Backup","password":"disposable-test-only","mode":"new"}
            try:
                b.configure(data)
            except b.Error:
                # This is a disposable loopback test server only. Never print
                # output or credentials from real user repositories.
                print(log.read_text(errors="replace")[-5000:],flush=True)
                raise
            file=self.home/"document.txt"
            file.write_text("encrypted remote backup")
            photos=self.home/"Pictures"
            photos.mkdir()
            photo=photos/"example [*?].txt"
            photo.write_text("encrypted photo")
            excluded=self.home/"not-selected.txt"
            excluded.write_text("not selected")
            b.save_backup()
            snapshot=b.snapshots()["snapshots"][0]["id"]
            file.write_text("current original remains intact")
            restored=Path(b.restore({"id":snapshot,"paths":[str(file),str(photos)]})["target"])
            self.assertEqual((restored/str(file).lstrip("/")).read_text(),"encrypted remote backup")
            self.assertEqual((restored/str(photo).lstrip("/")).read_text(),"encrypted photo")
            self.assertFalse((restored/str(excluded).lstrip("/")).exists())
            self.assertEqual(file.read_text(),"current original remains intact")
            self.assertEqual(restored.parent.name,"Tuxphone-Recovered")

    def test_unmetered_pending_and_app_sources(self):
        b.write("config.json",{"kind":"nextcloud","unmeteredOnly":True})
        with patch.object(b,"unmetered",return_value=False),patch.object(b,"restic") as restic:
            with self.assertRaisesRegex(b.Error,"metered"): b.save_backup(defer=True)
            restic.assert_not_called()
            self.assertEqual(b.read("pending.json")["waiting"],"metered")
        import platform
        good={"ref":"app/org.example.App/"+platform.machine()+"/stable","remote":"flathub","url":"https://flathub.org/repo"}
        changed={"ref":"app/org.example.Other/"+platform.machine()+"/stable","remote":"flathub","url":"https://other.example.org"}
        with patch.object(b,"flatpak_remotes",return_value={"flathub":good["url"]}),patch.object(b,"flatpak_inventory",return_value=[]),patch.object(b,"check_https"),patch.object(b,"execute") as run:
            result=b.reinstall_apps([good,changed])
            self.assertEqual(result["appsInstalled"],1)
            self.assertEqual(result["appsMissing"],[changed["ref"]])
            run.assert_called_once_with([b.FLATPAK,"install","--user","--noninteractive","--assumeyes","--","flathub",good["ref"]],timeout=1800)
        with patch.object(b,"execute",return_value="u 3"):
            self.assertFalse(b.unmetered())
        with patch.object(b,"execute",return_value="u 4"):
            self.assertTrue(b.unmetered())

    def test_retention_rejects_invalid_and_phone_local(self):
        for bad in (-1, 1, 3, True, "7", 365):
            with self.assertRaisesRegex(b.Error,"invalid"):
                b.options({"retentionDays":bad})
        self.assertEqual(b.options({})["retentionDays"],0)
        self.assertEqual(b.options({"excludeDownloads":True},{"retentionDays":14})["retentionDays"],14)
        with patch.object(b,"PHONE",True):
            with self.assertRaisesRegex(b.Error,"invalid"):
                b.configure_data({"kind":"local","local":str(self.repo),"password":"disposable-test-only"})

    def test_retention_only_current_device(self):
        restic=os.environ.get("TEST_RESTIC") or shutil.which(b.RESTIC)
        if not restic: self.skipTest("restic not installed")
        import datetime as dt
        with patch.object(b,"RESTIC",restic):
            b.configure({"kind":"local","mode":"new","local":str(self.repo),"password":"disposable-test-only"})
            config=b.require_config()
            old=(dt.datetime.now()-dt.timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
            f=self.home/"sample.txt"
            f.write_text("old version")
            b.restic(config,"backup","--quiet","--time",old,"--tag",b.TAG,str(self.home))
            matching=b.snapshots()["snapshots"][0]["id"]
            b.restic(config,"backup","--quiet","--time",old,"--tag",b.TAG,"--host","other-device",str(self.home))
            b.restic(config,"backup","--quiet","--time",old,"--tag","unrelated",str(self.home))
            before={x["id"] for x in b.snapshots()["snapshots"]}
            self.assertEqual(len(before),3)
            b.set_options({"retentionDays":7})
            self.assertEqual(len(b.snapshots()["snapshots"]),3)  # changing settings does not delete
            f.write_text("new version")
            b.save_backup()
            after={x["id"] for x in b.snapshots()["snapshots"]}
            self.assertEqual(len(after),3)
            self.assertNotIn(matching,after)
            self.assertTrue(before-{matching} <= after)
            self.assertEqual(b.read("status.json")["lastError"],"")

class MobilePackaging(unittest.TestCase):
    def test_restore_tree_ci_policy(self):
        selection=Backend("test_restore_tree_selection")
        with patch.dict(os.environ,{"TUXPHONE_RESTORE_TREE_TEST":"require"}),patch("shutil.which",return_value=None):
            with self.assertRaisesRegex(AssertionError,"Node.js is required"):
                selection.test_restore_tree_selection()
        with patch.dict(os.environ,{"TUXPHONE_RESTORE_TREE_TEST":"skip"}):
            with self.assertRaisesRegex(unittest.SkipTest,"already required on CI host"):
                selection.test_restore_tree_selection()

    def test_native_mobile_nextcloud_only(self):
        import hashlib
        import json
        import re
        root=Path(__file__).resolve().parent
        helper=root/"backupctl.py"
        self.assertEqual(hashlib.sha256(helper.read_bytes()).hexdigest(),"31c9a18564947c761e9ecce74b33b8a2e1818b6f22217c3588ab9df84d979c74")
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"tuxphone"/"backupctl.py"
            path.parent.mkdir()
            shutil.copyfile(helper,path)
            installed_spec=importlib.util.spec_from_file_location("mobile_backup",path)
            installed=importlib.util.module_from_spec(installed_spec)
            installed_spec.loader.exec_module(installed)
            self.assertTrue(installed.PHONE)
            self.assertEqual(installed.PREFIX,"tuxphone-backup")
            self.assertEqual(installed.TAG,"tuxphone-home")
            self.assertEqual(installed.RECOVERY.name,"Tuxphone-Recovered")
            with self.assertRaisesRegex(installed.Error,"invalid"):
                installed.configure_data({"kind":"local","local":tmp,"password":"disposable-test-only"})
        metadata=json.loads((root/"backup-kcm/kcm_tuxphone_backup.json").read_text())
        self.assertIn("handset",metadata["KPlugin"]["FormFactors"])
        qml=(root/"backup-kcm/ui/main.qml").read_text()
        self.assertIn('kind:"nextcloud"',qml)
        self.assertNotIn('FolderDialog',qml)
        self.assertNotIn('external drive',qml)
        self.assertNotIn('kind:"local"',qml)
        keys=set(re.findall(r'root\.tr\("([^"]+)"\)',qml))
        for po in (root/"backup-kcm/po").glob("*/*.po"):
            catalog=po.read_text()
            for key in keys:
                self.assertIn('msgid "'+key+'"',catalog,po.name+': '+key)
        self.assertEqual(len(list((root/"backup-kcm/po").glob("*/*.po"))),7)

if __name__ == "__main__":
    result=unittest.main(exit=False).result
    if os.environ.get("TUXPHONE_RESTORE_TREE_TEST")=="skip":
        expected=["__main__.Backend.test_restore_tree_selection"]
        skipped=[test.id() for test, _ in result.skipped]
        if skipped!=expected:
            raise SystemExit(f"Unexpected native backup test skips: {skipped}; expected {expected}")
    raise SystemExit(0 if result.wasSuccessful() else 1)
