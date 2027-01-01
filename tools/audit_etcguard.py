"""Audit the manifest and active unit from the mounted actual immutable image."""
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'mobile/etcguard'))
from etcguard_transaction import validate

def audit_etcguard(usr,version,*,qa=False):
    root=usr/'share/etcguard'
    manifest=json.loads((root/'manifest.json').read_text())
    if manifest['image']!=version:raise ValueError('etcguard manifest version mismatch')
    entries,_=validate(manifest,0,0)
    if not entries:raise ValueError('empty etcguard manifest')
    expected={entry.sha256 for entry in entries.values()}
    if {p.name for p in (root/'defaults').iterdir()}!=expected:raise ValueError('unexpected default blobs')
    for digest in expected:
        p=root/'defaults'/digest
        if p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise ValueError('bad etcguard blob')
    inventory=json.loads((root/'inventory.json').read_text())
    for row in inventory:
        if row['classification']=='tmpfiles-managed' and row['path'] in entries:raise ValueError('tmpfiles collision')
    for path in ('/etc/avahi/avahi-daemon.conf','/etc/pam.d','/etc/cups','/etc/xdg'):
        if any(x==path or x.startswith(path+'/') for x in entries):raise ValueError('factory link managed twice')
    unit=usr/'lib/systemd/system/tuxphone-etcguard.service'
    source=Path(__file__).resolve().parents[1]/'mobile/etcguard/tuxphone-etcguard.service'
    if unit.is_symlink() or unit.read_bytes()!=source.read_bytes():raise ValueError('etcguard unit mismatch')
    link=unit.parent/'sysinit.target.wants'/unit.name
    if not link.is_symlink() or str(link.readlink())!='../'+unit.name:raise ValueError('etcguard activation missing')
    if not (usr/'lib/etcguard/etcguard.pyz').is_file():raise ValueError('etcguard code missing')
    fixture = {x for x in manifest['declared'] if x.startswith('/etc/tuxphone-etcguard-qa/')}
    fixture_in_db = any(row['package']=='tuxphone-etcguard-qa' for row in inventory)
    if not qa and (fixture or fixture_in_db):raise ValueError('QA fixture outside native OTA qualification')
    if qa and (not fixture_in_db or not fixture or not fixture <= entries.keys()):
        raise ValueError('Missing or excluded Etcguard QA fixture defaults')
    print('ETCGUARD_IMAGE_AUDIT',version,len(entries))
