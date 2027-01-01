import tempfile
from pathlib import Path
import unittest
from contextlib import redirect_stderr
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch
import os
import json
import socket
import stat
import struct
import threading
from etcguard_boot import context,replacement_allowed,boot_entries,collect,query_boot_entries,_boot_control_replies,_BOOT_LIST_REQUEST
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
            dump=[dict(type='type2',source='esp',root=str(esp),path=str(esp/'EFI/Linux'/name),options=options) for name,options in entries()]
            # Real bootctl also reports a lower-cased loader-only selected entry.
            dump.append(dict(type='loader',source='esp',id='tuxphone_'+A+'_arm64.efi',path='/sys/firmware/efi/efivars/LoaderEntries'))
            self.assertEqual(boot_entries(dump,esp),entries())
            # Main/Debug profiles for one actual UKI are distinct, but duplicate
            # reports and conflicting signed identity must remain rejected.
            main=dict(dump[0],profile=0);debug=dict(dump[0],profile=1,options=dump[0]['options']+' debug')
            self.assertEqual(len(boot_entries([main,debug,dump[1],dump[2]],esp)),3)
            with self.assertRaises(ValueError):boot_entries(dump+[dict(dump[0])],esp)
            with self.assertRaises(ValueError):boot_entries([dict(dump[0],profile=True),dump[1],dump[2]],esp)
            for key,value in (('source','xbootldr'),('type','loader'),('root','/efi'),('options',None),('path',None)):
                altered=[dict(x) for x in dump];altered[0][key]=value
                with self.subTest(key=key),self.assertRaises(ValueError):boot_entries(altered,esp)
            (esp/'EFI/Linux'/f'Tuxphone_{C}_arm64.efi').touch()
            with self.assertRaises(ValueError):boot_entries(dump,esp)
            (esp/'EFI/Linux'/f'Tuxphone_{C}_arm64.efi').unlink()
            path=esp/'EFI/Linux'/entries()[0][0];path.unlink();path.symlink_to(esp/'EFI/Linux'/entries()[1][0])
            with self.assertRaises(ValueError):boot_entries(dump,esp)
    def test_missing_mount_diagnostic_remains_fail_closed(self):
        log=StringIO()
        with patch.object(Path,'is_mount',return_value=False), redirect_stderr(log):
            self.assertIsNone(collect(A))
        self.assertIn('stage=usr-mount',log.getvalue())
    def test_boot_control_failure_diagnostic_remains_fail_closed(self):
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
             patch('etcguard_boot.query_boot_entries',side_effect=ConnectionError('missing socket')) as helper, \
             redirect_stderr(log):
            self.assertIsNone(collect(A))
        helper.assert_called_once_with()
        self.assertIn('stage=boot-control-query reason=ConnectionError',log.getvalue())
    def test_current_mounted_verity_identity_still_required(self):
        def read(path):
            if str(path).endswith('/dm/name'):return 'usr'
            if str(path).endswith('/dm/uuid'):return 'CRYPT-VERITY-test'
            if str(path).endswith('/ro'):return '1'
            if str(path).endswith('/base/uevent'):return f'PARTNAME=tp-{A}'
            if str(path).endswith('/verity/uevent'):return f'PARTNAME=tp-{A}-v'
            raise AssertionError(path)
        raw=[{'type':'type2'}]
        with patch.object(Path,'is_mount',return_value=True), \
             patch.object(Path,'stat',return_value=SimpleNamespace(st_dev=os.makedev(253,0))), \
             patch.object(Path,'iterdir',return_value=[Path('/base'),Path('/verity')]), \
             patch.object(Path,'read_text',return_value=line(A,HA)), \
             patch('etcguard_boot.os.statvfs',return_value=SimpleNamespace(f_flag=os.ST_RDONLY)), \
             patch('etcguard_boot._read',side_effect=read), \
             patch('etcguard_boot.query_boot_entries',return_value=raw) as query, \
             patch('etcguard_boot.boot_entries',return_value=entries()) as actual:
            self.assertEqual(collect(A),context(line(A,HA),A,entries()))
            query.assert_called_once_with()
            actual.assert_called_once_with(raw,Path('/boot'))
            query.reset_mock()
            # Without the actual read-only verity device the host query is not trusted.
            with patch('etcguard_boot._read',return_value='not-verity'):
                self.assertIsNone(collect(A))
            query.assert_not_called()
    def test_varlink_real_readonly_multireply(self):
        client,server=socket.socketpair()
        received=[]
        def serve():
            with server:
                request=b''
                while not request.endswith(b'\0'):request+=server.recv(4096)
                received.append(json.loads(request[:-1]))
                first=json.dumps({'parameters':{'entry':{'type':'type2'}},'continues':True}).encode()+b'\0'
                last=json.dumps({'parameters':{'entry':{'type':'auto'}}}).encode()+b'\0'
                # Exercise partial and coalesced replies on a real Unix socket.
                server.sendall(first[:7]);server.sendall(first[7:]+last)
        with client:
            thread=threading.Thread(target=serve);thread.start()
            self.assertEqual(_boot_control_replies(client),[{'type':'type2'},{'type':'auto'}])
            thread.join(2);self.assertFalse(thread.is_alive())
        self.assertEqual(received,[{'method':'io.systemd.BootControl.ListBootEntries','parameters':{},'more':True}])
    def test_varlink_missing_duplicate_error_and_incomplete_replies(self):
        from unittest.mock import Mock
        for payload in (b'{"error":"io.systemd.BootControl.NoSuchBootEntry"}\0',
                        b'{"parameters":{"entry":{},"entry":{}}}\0',
                        b'{"parameters":{"entry":{}},"continues":"yes"}\0',
                        b'{"parameters":{"entry":{}},"continues":true}\0',
                        b'{"parameters":{"entry":{}}}\0extra',
                        b'{"parameters":{}}\0'):
            sock=Mock();sock.recv.side_effect=[payload,b'']
            with self.subTest(payload=payload),self.assertRaises(ValueError):_boot_control_replies(sock)
    def test_query_root_owned_socket_and_peer(self):
        from unittest.mock import MagicMock
        meta=SimpleNamespace(st_uid=0,st_mode=stat.S_IFSOCK|0o644)
        sock=MagicMock()
        sock.__enter__.return_value=sock
        sock.getsockopt.return_value=struct.pack('3i',1,0,0)
        sock.recv.return_value=b'{"parameters":{"entry":{"type":"auto"}}}\0'
        with patch.object(Path,'lstat',return_value=meta),patch('etcguard_boot.socket.socket',return_value=sock):
            self.assertEqual(query_boot_entries(),[{'type':'auto'}])
            sock.sendall.assert_called_once_with(_BOOT_LIST_REQUEST)
            sock.sendall.reset_mock()
            sock.getsockopt.return_value=struct.pack('3i',99,1000,1000)
            with self.assertRaises(ValueError):query_boot_entries()
            sock.sendall.assert_not_called()
            for bad in (SimpleNamespace(st_uid=1000,st_mode=stat.S_IFSOCK|0o644),
                        SimpleNamespace(st_uid=0,st_mode=stat.S_IFSOCK|0o666),
                        SimpleNamespace(st_uid=0,st_mode=stat.S_IFLNK|0o777)):
                with patch.object(Path,'lstat',return_value=bad),self.assertRaises(ValueError):query_boot_entries()
            sock.sendall.assert_not_called()
if __name__=='__main__':unittest.main()
