"""Tuxphone's own verified UKI/EROFS A/B identity, not desktop BLS."""
import os
from pathlib import Path
import re
import subprocess
import sys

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

def boot_entries(text,esp):
    # bootctl reports multiple profiles for one UKI. All must agree.
    entries=[]; entry=None
    for line in text.splitlines():
        key,sep,value=line.strip().partition(':')
        if not sep:continue
        value=value.strip()
        if key=='type':
            if entry and entry.get('source'):entries.append(entry)
            entry={'type':value}
        elif entry is not None and key in ('source','options'):
            if key in entry:raise ValueError('duplicate bootctl entry field')
            entry[key]=value
    if entry and entry.get('source'):entries.append(entry)
    result=[]
    for item in entries:
        path=Path(item['source'].split(' (on the EFI System Partition)',1)[0])
        if not path.name.startswith('Tuxphone_'):continue
        if not item['type'].startswith('Boot Loader Specification Type #2') or path.parent.resolve()!=esp/'EFI/Linux' or path.is_symlink() or not path.is_file() or 'options' not in item:
            raise ValueError('not an actual phone UKI')
        result.append((path.name,item['options']))
    actual={p.name for p in (esp/'EFI/Linux').glob('Tuxphone_*.efi')}
    if {name for name,_ in result}!=actual:raise ValueError('unreported UKI')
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
        stage='esp-detection'
        esp=Path(subprocess.check_output(['bootctl','--print-esp-path'],text=True,timeout=10).strip()).resolve()
        stage='esp-mount'
        if esp!=Path('/boot') or not esp.is_mount():
            raise ValueError('expected ESP mount absent')
        stage='bootctl-list'
        raw=subprocess.check_output(['bootctl','list','--no-pager'],text=True,timeout=10,env={**os.environ,'LC_ALL':'C','SYSTEMD_COLORS':'0'})
        stage='boot-entry-parse'
        entries=boot_entries(raw,esp)
        stage='running-identity'
        return context(Path('/proc/cmdline').read_text(),image,entries)
    except (OSError,ValueError,UnicodeError,subprocess.SubprocessError) as error:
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
