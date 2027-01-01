import tempfile
from pathlib import Path
import unittest
from contextlib import redirect_stderr
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch
import os
import subprocess
from etcguard_boot import context,replacement_allowed,boot_entries,collect
A='20270101000000';B='20270102000000';C='20270103000000';HA='a'*64;HB='b'*64;HC='c'*64
def line(slot,digest):return (f'usrhash={digest} quiet root=dissect mount.usr=dissect rw '
    'systemd.image_policy=esp=unprotected:usr=signed:root=unprotected+absent '
    f'systemd.image_filter=usr=tp-{slot}:usr-verity=tp-{slot}-v:usr-verity-sig=tp-{slot}-vs:root=Tuxphone-root:home=Tuxphone-home usrhash=')
def entries(a=A,ha=HA,b=B,hb=HB):
    return [(f'Tuxphone_{a}_arm64.efi',line(a,ha)),(f'Tuxphone_{b}_arm64+3.efi',line(b,hb))]
class BootTests(unittest.TestCase):
    def test_actual_pair(self):
        boot=context(line(B,HB),B,entries())
        self.assertTrue(replacement_allowed({'image':A,'hash':HA},A,boot))
    def test_initial_unknown(self):self.assertFalse(replacement_allowed(None,A,context(line(B,HB),B,entries())))
    def test_other_slot(self):self.assertFalse(replacement_allowed({'image':A,'hash':HA},A,context(line(B,HB),B,entries(C,HC))))
    def test_hash_changed(self):self.assertFalse(replacement_allowed({'image':A,'hash':HA},A,context(line(B,HB),B,entries(A,HC))))
    def test_rollback(self):self.assertTrue(replacement_allowed({'image':B,'hash':HB},B,context(line(A,HA),A,entries())))
    def test_wrong_manifest(self):
        with self.assertRaises(ValueError):context(line(A,HA),B,entries())
    def test_duplicate_hash(self):
        with self.assertRaises(ValueError):context(line(A,HA)+' usrhash='+HB,A,entries())
    def test_unsigned(self):
        with self.assertRaises(ValueError):context(line(A,HA).replace('usr=signed','usr=unprotected'),A,entries())
    def test_debug_profile_same_uki(self): self.assertEqual(len(context(line(A,HA),A,entries()+[(entries()[0][0],line(A,HA)+' debug')])['entries']),2)
    def test_ambiguous(self):
        with self.assertRaises(ValueError):context(line(A,HA),A,entries()+[(f'Tuxphone_{A}_arm64+2.efi',line(A,HA))])
    def test_different_profile_hash(self):
        with self.assertRaises(ValueError):context(line(A,HA),A,entries()+[(entries()[0][0],line(A,HC))])
    def test_unreported_uki(self):
        with tempfile.TemporaryDirectory() as tmp:
            esp=Path(tmp); (esp/'EFI/Linux').mkdir(parents=True)
            for name,_ in entries():(esp/'EFI/Linux'/name).touch()
            dump='\n'.join(f'type: Boot Loader Specification Type #2 (UKI, .efi)\nsource: {esp}/EFI/Linux/{name} (on the EFI System Partition)\noptions: {options}' for name,options in entries())
            self.assertEqual(boot_entries(dump,esp),entries())
            (esp/'EFI/Linux'/f'Tuxphone_{C}_arm64.efi').touch()
            with self.assertRaises(ValueError):boot_entries(dump,esp)
    def test_missing_mount_diagnostic_remains_fail_closed(self):
        log=StringIO()
        with patch.object(Path,'is_mount',return_value=False), redirect_stderr(log):
            self.assertIsNone(collect(A))
        self.assertIn('stage=usr-mount',log.getvalue())
    def test_bootctl_failure_diagnostic_remains_fail_closed(self):
        def read(path):
            if str(path).endswith('/dm/name'):return 'usr'
            if str(path).endswith('/dm/uuid'):return 'CRYPT-VERITY-test'
            if str(path).endswith('/ro'):return '1'
            if str(path).endswith('/base/uevent'):return f'PARTNAME=tp-{A}'
            if str(path).endswith('/verity/uevent'):return f'PARTNAME=tp-{A}-v'
            raise AssertionError(path)
        log=StringIO()
        with patch.object(Path,'is_mount',return_value=True), \
             patch.object(Path,'stat',return_value=SimpleNamespace(st_dev=os.makedev(253,0))), \
             patch.object(Path,'iterdir',return_value=[Path('/base'),Path('/verity')]), \
             patch('etcguard_boot.os.statvfs',return_value=SimpleNamespace(f_flag=os.ST_RDONLY)), \
             patch('etcguard_boot._read',side_effect=read), \
             patch('etcguard_boot.subprocess.check_output',side_effect=subprocess.CalledProcessError(1,'bootctl')) as helper, \
             redirect_stderr(log):
            self.assertIsNone(collect(A))
        helper.assert_called_once_with(['bootctl','--print-esp-path'],text=True,timeout=10)
        self.assertIn('stage=esp-detection reason=CalledProcessError',log.getvalue())
if __name__=='__main__':unittest.main()
