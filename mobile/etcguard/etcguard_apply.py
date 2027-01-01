"""Filesystem application for a signed etcguard plan (isolated-root prototype).

No daemon integration yet. Use directory descriptors and no-follow operations,
root-owned non-writable parents, and no-clobber creation. Run before ordinary
services start; the journal/lock caller must prevent another migration.
"""
import errno
import hashlib
import os
from pathlib import PurePosixPath
import secrets
import stat

from conffile_policy import File, Live, valid_path

_MAX=1024*1024

class UnsafePath(Exception): pass


def _check_dir(fd, uid, gid):
    s=os.fstat(fd)
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=uid or s.st_gid!=gid or stat.S_IMODE(s.st_mode)&0o022:
        raise UnsafePath('unsafe directory owner or permissions')


def _parent(root, path, dirs, *, create=False, uid=0, gid=0):
    if not valid_path(path): raise UnsafePath('invalid path')
    parts=PurePosixPath(path).parts[1:]
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    pref=''
    try:
        for name in parts[:-1]:
            pref+='/'+name
            try: child=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            except FileNotFoundError:
                if not create: raise
                meta=dirs.get(pref)
                if pref=='/etc' or not isinstance(meta,dict) or meta.get('uid')!=uid or meta.get('gid')!=gid or meta.get('mode') not in (0o755,0o750,0o700):
                    raise UnsafePath('missing directory not authorized by manifest')
                created=False
                try: os.mkdir(name,0o700,dir_fd=fd);created=True
                except FileExistsError: pass
                child=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                try:
                    _check_dir(child,uid,gid)
                    # Correct the service's restrictive umask only for a
                    # directory we exclusively created, never an existing one.
                    if created:
                        os.fchmod(child,meta['mode']);os.fsync(child)
                    os.fsync(fd)
                except BaseException:os.close(child);raise
            try: _check_dir(child,uid,gid)
            except BaseException: os.close(child);raise
            os.close(fd);fd=child
        return fd,parts[-1]
    except BaseException:
        os.close(fd);raise


def _observe_at(fd,name):
    try: f=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
    except FileNotFoundError: return Live('absent')
    except OSError: return Live('blocked')
    try:
        s=os.fstat(f)
        if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_size>_MAX: return Live('blocked')
        digest=hashlib.sha256();size=0
        while True:
            chunk=os.read(f,65536)
            if not chunk: break
            size+=len(chunk)
            if size>_MAX:return Live('blocked')
            digest.update(chunk)
        end=os.fstat(f)
        if size!=s.st_size or (s.st_size,s.st_mtime_ns,s.st_ctime_ns)!=(end.st_size,end.st_mtime_ns,end.st_ctime_ns):return Live('blocked')
        mode=stat.S_IMODE(s.st_mode)
        if mode>0o777:return Live('blocked')
        return Live('regular',File(digest.hexdigest(),mode,s.st_uid,s.st_gid))
    except (OSError,ValueError):return Live('blocked')
    finally:os.close(f)


def observe(root,path,*,uid=0,gid=0):
    try: fd,name=_parent(root,path,{},uid=uid,gid=gid)
    except FileNotFoundError:return Live('absent')
    except (OSError,UnsafePath):return Live('blocked')
    try:return _observe_at(fd,name)
    finally:os.close(fd)


def apply(root,path,action,previous,new,data,dirs,*,uid=0,gid=0):
    """One authorized operation; never overwrite a newly observed divergence.

    Returns applied, already-current, or preserved. Does not delete targets.
    Caller is responsible for verified manifests and migration locking.
    """
    if action not in {'create','replace'}: raise ValueError('unexpected action')
    if new.uid!=uid or new.gid!=gid or new.mode not in (0o644,0o444) or len(data)>_MAX or hashlib.sha256(data).hexdigest()!=new.sha256:
        raise ValueError('untrusted or invalid default')
    try:fd,name=_parent(root,path,dirs,create=action=='create',uid=uid,gid=gid)
    except (OSError,UnsafePath):return 'preserved'
    temp=None
    try:
        state=_observe_at(fd,name)
        if state==Live('regular',new):return 'already-current'
        expected=Live('absent') if action=='create' else Live('regular',previous)
        if state!=expected:return 'preserved'
        temp='.etcguard-'+secrets.token_hex(16)
        w=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
        try:
            with os.fdopen(w,'wb',closefd=False) as f:f.write(data);f.flush()
            if (os.fstat(w).st_uid,os.fstat(w).st_gid)!=(uid,gid):os.fchown(w,uid,gid)
            os.fchmod(w,new.mode);os.fsync(w)
        finally:os.close(w)
        # Re-read after preparing temporary file; don't clobber a user change.
        if _observe_at(fd,name)!=expected:return 'preserved'
        if action=='create':
            try:os.link(temp,name,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
            except FileExistsError:return 'preserved'
            os.unlink(temp,dir_fd=fd);temp=None
        else:
            os.replace(temp,name,src_dir_fd=fd,dst_dir_fd=fd);temp=None
        os.fsync(fd)
        if _observe_at(fd,name)!=Live('regular',new):raise OSError('installed file did not match default')
        return 'applied'
    finally:
        if temp is not None:
            try:os.unlink(temp,dir_fd=fd)
            except FileNotFoundError:pass
        os.close(fd)
