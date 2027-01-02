"""Capture authenticated, pristine Debian conffiles from an offline image.

The package database is part of the *build root*. Never run capture on a
user's mutable installation. The manifest and content-addressed defaults are
stored in the signed image. Inventory records are separate from active policy.
"""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat

from conffile_policy import File, valid_path

_MD5 = re.compile(r"[a-f0-9]{32}\Z")
_MAX = 1024 * 1024  # don't put huge resources or arbitrary binaries in the manifest
# Exclusions cover identity, trust, credentials, authorization, machine-local
# state, TuxOS-overridden service management and special OS critical defaults.
# Additional exclusions from the actual staged image audit are expected.
_PROTECTED = (
    '/etc/apt', '/etc/ssl', '/etc/ssh', '/etc/pam.d', '/etc/security',
    '/etc/sudoers', '/etc/sudoers.d', '/etc/polkit-1', '/etc/systemd',
    '/etc/NetworkManager/system-connections', '/etc/wireguard', '/etc/crypttab',
    '/etc/fstab', '/etc/hostname', '/etc/hosts', '/etc/machine-id', '/etc/passwd',
    '/etc/group', '/etc/shadow', '/etc/gshadow', '/etc/subuid', '/etc/subgid',
    '/etc/nsswitch.conf', '/etc/resolv.conf', '/etc/ld.so.conf', '/etc/ld.so.conf.d',
    '/etc/boot', '/etc/initramfs-tools', '/etc/kernel', '/etc/default/grub',
    '/etc/dpkg', '/etc/login.defs', '/etc/locale.gen', '/etc/default/locale',
    '/etc/xdg', '/etc/plasmalogin.conf', '/etc/cups/cupsd.conf', '/etc/cups/cups-files.conf',
)
_SECRET = re.compile(r'(?:^|[./_-])(private|secrets?|passwords?|credentials?|tokens?|keytabs?|keys?)(?:[./_-]|$)', re.I)


def conffiles(status_text):
    """Parse dpkg status, retaining non-active conffiles in inventory."""
    out=[]
    for para in re.split(r'\n[ \t]*\n',status_text):
        if not para.strip(): continue
        fields={}; key=None
        for line in para.splitlines():
            if line.startswith((' ','\t')):
                if key: fields[key]+='\n'+line[1:]
            else:
                key,sep,value=line.partition(':')
                if not sep: raise ValueError('malformed dpkg status')
                fields[key]=value.lstrip()
        if fields.get('Status')!='install ok installed': continue
        pkg=fields.get('Package'); ver=fields.get('Version')
        if not pkg or not ver: raise ValueError('incomplete installed package')
        for item in fields.get('Conffiles','').splitlines():
            if not item.strip(): continue
            # dpkg's status writer appends obsolete and/or remove-on-upgrade
            # flags and uses newconffile in place of an absent hash. Such
            # declarations never authorize restoring a default. Paths can
            # contain spaces; parse from the hash and known flags.
            m=re.fullmatch(r'\s*(/[^\n]+?)\s+([a-f0-9]{32}|newconffile)(?:\s+(obsolete))?(?:\s+(remove-on-upgrade))?\s*',item)
            if not m: raise ValueError(f'malformed conffile declaration for {pkg}')
            path,md5,obsolete,remove=m.groups()
            inactive=remove or obsolete or ('unknown-hash' if md5=='newconffile' else None)
            out.append((pkg,ver,path,md5,inactive))
    return out


def protected(path):
    return any(path==x or path.startswith(x+'/') for x in _PROTECTED) or bool(_SECRET.search(path))


def read_stock(root, path, *, expected_uid=0, expected_gid=0):
    """Read only normal files beneath root with no symlink traversals."""
    if not valid_path(path): raise ValueError('unsafe path')
    parts=PurePosixPath(path).parts[1:]
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    dirs={}; prefix=""
    try:
        for part in parts[:-1]:
            nfd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd); fd=nfd
            ds=os.fstat(fd); prefix+="/"+part
            dm=stat.S_IMODE(ds.st_mode)
            if ds.st_uid!=expected_uid or ds.st_gid!=expected_gid or dm not in (0o755,0o750,0o700):
                raise ValueError("unsupported directory ownership/mode")
            if prefix!="/etc": dirs[prefix]={"mode":dm,"uid":ds.st_uid,"gid":ds.st_gid}
        f=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        try:
            s=os.fstat(f)
            if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_size>_MAX: raise ValueError('not a bounded ordinary file')
            data=b''
            while len(data)<=_MAX:
                chunk=os.read(f,min(65536,_MAX+1-len(data)))
                if not chunk: break
                data+=chunk
            if len(data)>_MAX or len(data)!=s.st_size: raise ValueError('file changed during read')
            return data,File(hashlib.sha256(data).hexdigest(),stat.S_IMODE(s.st_mode),s.st_uid,s.st_gid),dirs
        finally: os.close(f)
    finally: os.close(fd)


def capture(root, status_text, *, image_id, expected_uid=0, expected_gid=0, managed=None):
    """Return manifest, default blobs and non-secret inventory, without writes."""
    if not re.fullmatch(r'[A-Za-z0-9._-]{1,100}',image_id): raise ValueError('invalid image identifier')
    inventory=[]; entries={}; blobs={}; directories={}
    for pkg,ver,path,md5,inactive in conffiles(status_text):
        row={'package':pkg,'version':ver,'path':path}
        if inactive: row['classification']=inactive
        elif not valid_path(path): row['classification']='out-of-scope'
        elif protected(path): row['classification']='protected'
        elif managed is not None and managed(path): row['classification']='tmpfiles-managed'
        else:
            try: data,f,dirs=read_stock(root,path,expected_uid=expected_uid,expected_gid=expected_gid)
            except FileNotFoundError: row['classification']='missing-in-image'
            except (ValueError,OSError): row['classification']='nonregular-or-unreadable'
            else:
                if hashlib.md5(data,usedforsecurity=False).hexdigest()!=md5:
                    row['classification']='build-customized'
                elif f.uid!=expected_uid or f.gid!=expected_gid or f.mode not in (0o644,0o444):
                    row['classification']='restricted-metadata'
                elif b'\x00' in data:
                    row['classification']='nontext'
                else:
                    row['classification']='pristine-default'
                    entry={'sha256':f.sha256,'mode':f.mode,'uid':f.uid,'gid':f.gid}
                    if path in entries and entries[path]!=entry: raise ValueError('conflicting declaration')
                    entries[path]=entry;blobs[f.sha256]=data
                    for directory,meta in dirs.items():
                        if directory in directories and directories[directory]!=meta: raise ValueError("conflicting directory metadata")
                        directories[directory]=meta
        inventory.append(row)
    return {'schema':1,'image':image_id,'entries':entries,'directories':directories,'declared':sorted({r['path'] for r in inventory if valid_path(r['path'])})},blobs,inventory
