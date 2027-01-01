"""Tuxphone's own verified UKI/EROFS A/B identity, not desktop BLS."""
import json
import os
from pathlib import Path
import re
import socket
import stat
import struct
import sys
import time

_VERSION=re.compile(r'[0-9]{14}\Z')
_HASH=re.compile(r'[0-9a-f]{64}\Z')
_ENTRY=re.compile(r'Tuxphone_([0-9]{14})_arm64(?:\+[0-9]+(?:-[0-9]+)?)?\.efi\Z')

def _identity(slot,root_hash):
    if not isinstance(slot,str) or not isinstance(root_hash,str) or not _VERSION.fullmatch(slot) or not _HASH.fullmatch(root_hash):
        raise ValueError('invalid boot identity')
    return {'image':slot,'hash':root_hash}

def cmdline_identity(cmdline):
    fields=cmdline.split()
    hashes=[x.split('=',1)[1] for x in fields if x.startswith('usrhash=')]
    # mkosi appends an empty usrhash placeholder after the signed actual hash.
    valid=[x for x in hashes if x]
    if len(valid)!=1 or len(hashes)>2:raise ValueError('ambiguous usrhash')
    filt,=[x.split('=',1)[1] for x in fields if x.startswith('systemd.image_filter=')]
    m=re.fullmatch(r'usr=tp-([0-9]{14}):usr-verity=tp-\1-v:usr-verity-sig=tp-\1-vs:root=Tuxphone-root:home=Tuxphone-home',filt)
    policies=[x.split('=',1)[1] for x in fields if x.startswith('systemd.image_policy=')]
    if not m or len(policies)!=1 or 'usr=signed' not in policies[0].split(':') or fields.count('root=dissect')!=1 or fields.count('mount.usr=dissect')!=1:
        raise ValueError('not a signed phone slot')
    return _identity(m.group(1),valid[0])

def context(cmdline,image,entries):
    current=cmdline_identity(cmdline)
    if current['image']!=image:raise ValueError('manifest/slot mismatch')
    known={}
    seen={}
    for name,options in entries:
        m=_ENTRY.fullmatch(name)
        if not m:raise ValueError('invalid UKI name')
        identity=cmdline_identity(options)
        slot=m.group(1)
        if identity['image']!=slot:raise ValueError('UKI identity mismatch')
        if slot in known and (known[slot]!=identity['hash'] or seen[slot]!=name):
            raise ValueError('ambiguous UKI version')
        known[slot]=identity['hash'];seen[slot]=name
    if len(known)>2 or known.get(image)!=current['hash']:raise ValueError('ambiguous or absent boot set')
    return {'current':current,'entries':known}

_BOOT_CONTROL=Path('/run/systemd/io.systemd.BootControl')
_BOOT_LIST_REQUEST=b'{"method":"io.systemd.BootControl.ListBootEntries","parameters":{},"more":true}\0'
# Only the existing read-only method is invoked. BootControl also has other
# privileged methods; we do not expose them or grant any additional access.
_MAX_BOOT_REPLY=1024*1024

def _unique_json(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('duplicate BootControl response field')
        result[key]=value
    return result

def _boot_control_replies(sock):
    """Read the bounded Varlink multi-reply stream; require a terminal result."""
    sock.sendall(_BOOT_LIST_REQUEST)
    entries=[];pending=b'';total=0
    deadline=time.monotonic()+20
    while True:
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('BootControl response deadline exceeded')
        sock.settimeout(remaining)
        part=sock.recv(65536)
        if not part:raise ValueError('incomplete BootControl response')
        total+=len(part)
        if total>_MAX_BOOT_REPLY:raise ValueError('oversized BootControl response')
        pending+=part
        while b'\0' in pending:
            raw,pending=pending.split(b'\0',1)
            reply=json.loads(raw,object_pairs_hook=_unique_json)
            if not isinstance(reply,dict) or set(reply)-{'parameters','continues'}:
                raise ValueError('BootControl error or invalid response')
            parameters=reply.get('parameters')
            more=reply.get('continues',False)
            if not isinstance(more,bool) or not isinstance(parameters,dict) or set(parameters)!={'entry'} or not isinstance(parameters['entry'],dict):
                raise ValueError('invalid BootControl entry')
            entries.append(parameters['entry'])
            if not more:
                if pending:raise ValueError('unexpected extra BootControl response')
                return entries

def query_boot_entries():
    """Ask the existing host bootctl service to verify ESP and list UKIs."""
    metadata=_BOOT_CONTROL.lstat()
    if not stat.S_ISSOCK(metadata.st_mode) or metadata.st_uid!=0 or metadata.st_mode&0o022:
        raise ValueError('unexpected BootControl socket ownership or mode')
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
        sock.settimeout(10)
        sock.connect(str(_BOOT_CONTROL))
        pid,uid,gid=struct.unpack('3i',sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize('3i')))
        if uid!=0 or pid<=0:
            raise ValueError('unexpected BootControl peer')
        return _boot_control_replies(sock)

def boot_entries(entries,esp):
    # The systemd host service verifies the real ESP via privileged bootctl,
    # outside our PrivateDevices namespace. Accept only actual Type #2 UKIs
    # rooted at /boot and verified as ESP entries, never loader-only reports.
    result=[];profiles=set()
    for item in entries:
        if item.get('type') not in ('type1','type2','loader','auto') or item.get('source') not in ('esp','xbootldr'):
            raise ValueError('unknown BootControl entry type or source')
        raw=item.get('path')
        if raw is not None and not isinstance(raw,str):
            raise ValueError('invalid BootControl path')
        if item['type']=='type2' and not raw:
            raise ValueError('missing Type #2 boot entry path')
        if not raw:continue
        path=Path(raw)
        if not path.name.startswith('Tuxphone_'):continue
        if item['type']!='type2' or item['source']!='esp' or not isinstance(item.get('root'),str) or Path(item['root'])!=esp or path.parent.resolve()!=esp/'EFI/Linux' or path.is_symlink() or not path.is_file() or not isinstance(item.get('options'),str):
            raise ValueError('not an actual phone UKI on verified ESP')
        profile=item.get('profile')
        if profile is not None and (type(profile) is not int or profile<0):raise ValueError('invalid UKI profile')
        key=(path.name,profile)
        if key in profiles:raise ValueError('duplicate UKI profile')
        profiles.add(key)
        result.append((path.name,item['options']))
    actual={p.name for p in (esp/'EFI/Linux').glob('Tuxphone_*.efi')}
    if not actual or {name for name,_ in result}!=actual:raise ValueError('unreported or absent UKI')
    return result

def _read(path):return path.read_text().strip()

def collect(image):
    """Require installed read-only DM-verity backing and matching UKI pair."""
    stage='usr-mount'
    try:
        usr=Path('/usr')
        if not usr.is_mount() or not (os.statvfs(usr).f_flag&os.ST_RDONLY):
            raise ValueError('usr is not a read-only mount')
        stage='dm-verity'
        dev=usr.stat().st_dev
        dm=Path(f'/sys/dev/block/{os.major(dev)}:{os.minor(dev)}')
        if _read(dm/'dm/name')!='usr' or not _read(dm/'dm/uuid').startswith('CRYPT-VERITY-') or _read(dm/'ro')!='1':
            raise ValueError('usr is not an expected read-only verity device')
        stage='dm-slaves'
        labels=[]
        for slave in (dm/'slaves').iterdir():
            props=dict(line.split('=',1) for line in _read(slave/'uevent').splitlines() if '=' in line)
            labels.append(props.get('PARTNAME'))
        if sorted(labels,key=str)!=sorted([f'tp-{image}',f'tp-{image}-v']):
            raise ValueError('verity backing partition labels do not match image')
        stage='boot-control-query'
        # Privileged raw ESP probing in bootctl cannot work under PrivateDevices.
        # The existing systemd socket performs that same check on the host.
        raw=query_boot_entries()
        esp=Path('/boot')
        stage='boot-entry-parse'
        entries=boot_entries(raw,esp)
        # Accessing the actual UKIs above also triggers an ESP automount.
        stage='esp-mount'
        if not esp.is_mount():
            raise ValueError('expected ESP mount absent')
        stage='running-identity'
        return context(Path('/proc/cmdline').read_text(),image,entries)
    except (OSError,ValueError,UnicodeError) as error:
        # Do not hide the exact verification stage in a generic runtime error.
        # No command-line hashes, manifest contents or local file contents logged.
        detail=str(error) if type(error) is ValueError else type(error).__name__
        print(f'ETCGUARD_BOOT_CHECK_FAILED stage={stage} reason={detail}',file=sys.stderr,flush=True)
        return None

def replacement_allowed(prior,prior_image,boot):
    if not isinstance(prior,dict) or set(prior)!={'image','hash'} or not boot:return False
    try:
        prev=_identity(prior['image'],prior['hash'])
        now=_identity(boot['current']['image'],boot['current']['hash'])
        return prev['image']==prior_image and prev['image']!=now['image'] and boot['entries']=={prev['image']:prev['hash'],now['image']:now['hash']}
    except (KeyError,TypeError,ValueError):return False
