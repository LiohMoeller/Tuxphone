import hashlib
import importlib.util
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import sys
from unittest.mock import patch

path=Path(__file__).resolve().parents[3]/"ci/capture-sid-index.py"
spec=importlib.util.spec_from_file_location("capture_sid_index",path)
capture_sid_index=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=capture_sid_index
spec.loader.exec_module(capture_sid_index)
from capture_sid_index import capture, release_hashes, package_rows, BASE, COMPONENTS, KEYRING

NOW=datetime(2027,1,1,tzinfo=timezone.utc)
ARCH="arm64"
DATA=b"Package: glib-networking\nVersion: 2.90.1-1\nArchitecture: arm64\n\nPackage: glib-networking-common\nVersion: 2.90.1-1\nArchitecture: all\n\n"
EXPECTED=(hashlib.sha256(DATA).hexdigest(),len(DATA))

def release(origin="Debian",suite="unstable",codename="sid",expiry=NOW+timedelta(days=7)):
    return (f"Origin: {origin}\nSuite: {suite}\nCodename: {codename}\n"
            f"Date: {format_datetime(NOW-timedelta(hours=1))}\nValid-Until: {format_datetime(expiry)}\nSHA256:\n"
            +"".join(f" {EXPECTED[0]} {EXPECTED[1]} {c}/binary-{ARCH}/Packages\n" for c in COMPONENTS))

class SidIndexTests(unittest.TestCase):
    def test_exact_new_package_version_and_all_arch(self):
        self.assertEqual(package_rows(DATA,EXPECTED,ARCH),{
            ("glib-networking","2.90.1-1","arm64"),
            ("glib-networking-common","2.90.1-1","all")})
    def test_wrong_hash_or_size(self):
        for expected in (("0"*64,len(DATA)),(EXPECTED[0],len(DATA)+1)):
            with self.assertRaises(ValueError):package_rows(DATA,expected,ARCH)
    def test_wrong_archive_expiry_or_duplicate_release(self):
        for text in (release(origin="Foreign"),release(suite="testing"),release(codename="forky"),
                     release(expiry=NOW), release()+"Origin: Debian\n"):
            with self.assertRaises(ValueError):release_hashes(text,NOW)
    def test_corrupt_package_data_even_if_hash_matches(self):
        for data in (b"",b"Package: p\nVersion: 1\nArchitecture: amd64\n",
                     b"Package: p\nVersion: 1\nVersion: 2\nArchitecture: all\n"):
            with self.assertRaises((ValueError,KeyError)):
                package_rows(data,(hashlib.sha256(data).hexdigest(),len(data)),ARCH)
    def test_capture_only_expected_authenticated_lists(self):
        with TemporaryDirectory() as tmp:
            lists=Path(tmp)
            (lists/(BASE+"InRelease")).touch()
            for c in COMPONENTS:
                (lists/(BASE+f"{c}_binary-{ARCH}_Packages.lz4")).touch()
            (lists/"deb.phosh.mobi_nightly_dists_forky-nightly_main_binary-arm64_Packages.lz4").touch()
            seen=[]
            def verify(args,**kwargs):
                self.assertEqual(args[:4],["sqv","--keyring",KEYRING,"--output"])
                self.assertEqual(args[5:],["--cleartext",str(lists/(BASE+"InRelease"))])
                self.assertEqual(kwargs,{"check":True})
                output=Path(args[4])
                self.assertFalse(output.exists())
                output.write_text(release())
                seen.append(args)
            def command(args,**kwargs):
                seen.append(args)
                self.assertEqual(args[:2],["/usr/lib/apt/apt-helper","cat-file"])
                self.assertTrue(Path(args[-1]).name.startswith(BASE))
                return DATA
            with patch.object(capture_sid_index.subprocess,"run",side_effect=verify), \
                 patch.object(capture_sid_index.subprocess,"check_output",side_effect=command):
                self.assertEqual(len(capture(lists,ARCH,NOW)),2)
                self.assertEqual(len(seen),4)
                # Do not silently fall back to the stale initial index.
                (lists/(BASE+f"main_binary-{ARCH}_Packages.gz")).touch()
                with self.assertRaises(ValueError):capture(lists,ARCH,NOW)
                (lists/(BASE+f"main_binary-{ARCH}_Packages.gz")).unlink()
                (lists/(BASE+f"main_binary-{ARCH}_Packages.lz4")).unlink()
                with self.assertRaises(ValueError):capture(lists,ARCH,NOW)
            # Even a verifier that emitted bytes before failing is never trusted.
            def rejected(args,**kwargs):
                Path(args[4]).write_text(release())
                raise __import__("subprocess").CalledProcessError(1,"sqv")
            with patch.object(capture_sid_index.subprocess,"run",side_effect=rejected), \
                 patch.object(capture_sid_index.subprocess,"check_output") as package_reader:
                with self.assertRaises(__import__("subprocess").CalledProcessError):capture(lists,ARCH,NOW)
                package_reader.assert_not_called()
            with patch.object(capture_sid_index.subprocess,"run",side_effect=FileNotFoundError("sqv")), \
                 patch.object(capture_sid_index.subprocess,"check_output") as package_reader:
                with self.assertRaises(FileNotFoundError):capture(lists,ARCH,NOW)
                package_reader.assert_not_called()
