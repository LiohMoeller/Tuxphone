"""Root-only durable manifest transaction. Prototype; native qualification pending.

Same manifest -> no migration. On unknown/legacy first boot, establish baseline
without touching /etc. On interrupted transition, resume the same target only;
a rollback to the previous image restores only proven unchanged replaced files.
An unrelated target during a pending transaction is fail-closed.
"""
from dataclasses import asdict
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat

from conffile_policy import File, Live, plan, valid_path
from etcguard_apply import apply, observe
from etcguard_manifest import protected
from etcguard_boot import replacement_allowed

_MAX_STATE=32*1024*1024


def validate(m,uid,gid):
    if not isinstance(m,dict) or set(m)!={'schema','image','entries','directories','declared'} or m['schema']!=1 or not isinstance(m['image'],str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,100}',m['image']):raise ValueError('invalid manifest')
    if not isinstance(m['entries'],dict) or not isinstance(m['directories'],dict) or not isinstance(m['declared'],list) or len(m['declared'])>50000:raise ValueError('invalid manifest collection')
    declared=set(m['declared'])
    if len(declared)!=len(m['declared']) or not all(isinstance(p,str) and valid_path(p) for p in declared) or not set(m['entries'])<=declared:raise ValueError('invalid declarations')
    entries={}
    for p,meta in m['entries'].items():
        if protected(p) or not isinstance(meta,dict) or set(meta)!={'sha256','mode','uid','gid'}:raise ValueError('invalid file entry')
        x=File(**meta)
        if x.uid!=uid or x.gid!=gid or x.mode not in (0o444,0o644):raise ValueError('untrusted file metadata')
        entries[p]=x
    for p,meta in m['directories'].items():
        if not valid_path(p) or not isinstance(meta,dict) or set(meta)!={'mode','uid','gid'} or meta['mode'] not in (0o755,0o750,0o700) or meta['uid']!=uid or meta['gid']!=gid:raise ValueError('untrusted directory metadata')
    return entries,declared


def digest(m):return hashlib.sha256(json.dumps(m,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def _secure_file(fd,uid,gid):
    s=os.fstat(fd)
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_uid!=uid or s.st_gid!=gid or stat.S_IMODE(s.st_mode)!=0o600:raise ValueError('unsafe journal file')


def _load(fd,uid,gid):
    try:f=os.open('state.json',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
    except FileNotFoundError:return None
    try:
        _secure_file(f,uid,gid)
        with os.fdopen(f,'rb',closefd=False) as stream:raw=stream.read(_MAX_STATE+1)
        if len(raw)>_MAX_STATE:raise ValueError('journal too large')
        state=json.loads(raw)
        if not isinstance(state,dict) or set(state) not in ({'baseline','pending','seen_paths'},{'baseline','pending','seen_paths','boot'}):raise ValueError('invalid journal')
        return state
    finally:os.close(f)


def _save(fd,state,uid,gid):
    raw=json.dumps(state,sort_keys=True,separators=(',',':')).encode()
    if len(raw)>_MAX_STATE:raise ValueError('journal too large')
    name='.state-'+secrets.token_hex(12)
    w=os.open(name,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600,dir_fd=fd)
    try:
        with os.fdopen(w,'wb',closefd=False) as stream:stream.write(raw);stream.flush()
        if (os.fstat(w).st_uid,os.fstat(w).st_gid)!=(uid,gid):os.fchown(w,uid,gid)
        os.fchmod(w,0o600);os.fsync(w)
        os.replace(name,'state.json',src_dir_fd=fd,dst_dir_fd=fd);name=None
        os.fsync(fd)
    finally:
        os.close(w)
        if name:
            try:os.unlink(name,dir_fd=fd)
            except FileNotFoundError:pass


def _make_dir(state_dir,uid,gid):
    try:os.mkdir(state_dir,0o700)
    except FileExistsError:pass
    fd=os.open(state_dir,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    s=os.fstat(fd)
    if s.st_uid!=uid or s.st_gid!=gid or stat.S_IMODE(s.st_mode)!=0o700:
        os.close(fd);raise ValueError('unsafe state directory')
    return fd


def migrate(root,state_dir,current,blobs,*,allow_updates=False,boot=None,boot_required=False,uid=0,gid=0,after_apply=None):
    """Run migration, injecting after_apply only in a disposable test fixture.

    `blobs` supplies only SHA-verified current defaults; rollback uses current
    previous-slot defaults, not mutable storage. `allow_updates` is a separate
    boot-protocol gate: leave false until real A/B rollback proves compatibility.
    """
    cur,decl=validate(current,uid,gid)
    current_boot=boot.get("current") if boot_required and boot else None
    def record(baseline,pending,seen,identity):
        return {"baseline":baseline,"pending":pending,"seen_paths":sorted(seen),"boot":identity}
    def validate_blobs():
        for entry in cur.values():
            if entry.sha256 not in blobs or hashlib.sha256(blobs[entry.sha256]).hexdigest()!=entry.sha256:raise ValueError('missing or corrupt signed default')
    fd=_make_dir(state_dir,uid,gid)
    lock=None
    try:
        lock=os.open('lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600,dir_fd=fd)
        _secure_file(lock,uid,gid);fcntl.flock(lock,fcntl.LOCK_EX)
        state=_load(fd,uid,gid)
        if state is None:
            validate_blobs()
            _save(fd,record(current,None,decl,current_boot),uid,gid)
            return {'status':'bootstrap-preserve','operations':[]}
        prior,pdecl=validate(state['baseline'],uid,gid); pending=state['pending']
        if boot_required:
            allow_updates=allow_updates and replacement_allowed(state.get('boot'),state['baseline']['image'],boot)
        if not isinstance(state['seen_paths'],list) or len(state['seen_paths'])>100000 or not all(isinstance(p,str) and valid_path(p) for p in state['seen_paths']):raise ValueError('invalid history')
        seen_paths=set(state['seen_paths']) | pdecl
        if pending is None and digest(state['baseline'])==digest(current):
            # Adopt proof on the same signed image if the previous boot did
            # not have usable ESP metadata. No default payload or /etc scan.
            if boot_required and current_boot and state.get('boot')!=current_boot:
                _save(fd,record(current,None,seen_paths,current_boot),uid,gid)
            return {'status':'unchanged','operations':[]}
        validate_blobs()
        if pending is None:
            live={p:observe(root,p,uid=uid,gid=gid) for p in cur}
            decisions=plan(prior,cur,live,allow_updates=allow_updates,previous_declared=seen_paths)
            pending={'target':current,'target_boot':current_boot,'operations':[{'path':d.path,'action':d.action,'status':'planned'} for d in decisions if d.action in {'create','replace'}]}
            state['pending']=pending;_save(fd,state,uid,gid)
        else:
            if set(pending) not in ({'target','operations'},{'target','target_boot','operations'}) or not isinstance(pending['operations'],list):raise ValueError('invalid pending journal')
            target,tdecl=validate(pending['target'],uid,gid)
            if digest(pending['target'])!=digest(current):
                if digest(state['baseline'])!=digest(current):raise ValueError('unrelated target during migration')
                # Rollback during a still-pending migration: only restore an
                # original default when the target digest/mode/owner remains
                # exactly the applied new default. Never delete new paths.
                restored=[]
                for op in pending['operations']:
                    p=op.get('path')
                    if p in cur and p in target and op.get('action')=='replace' and op.get('status')!='planned':
                        if boot_required and not replacement_allowed(pending.get('target_boot'),pending['target']['image'],boot):
                            raise ValueError('interrupted rollback boot identity not authorized')
                        result=apply(root,p,'replace',target[p],cur[p],blobs[cur[p].sha256],current['directories'],uid=uid,gid=gid)
                        restored.append((p,result))
                _save(fd,record(current,None,seen_paths | tdecl,current_boot),uid,gid)
                return {'status':'rolled-back-interrupted','operations':restored}
        if boot_required and pending.get('target_boot') and pending.get('target_boot')!=current_boot:
            raise ValueError('pending boot identity changed')
        ops=pending['operations']; seen=set();results=[]
        for op in ops:
            if not isinstance(op,dict) or set(op)!={'path','action','status'}:raise ValueError('invalid operation')
            p=op['path'];action=op['action'];status=op['status']
            if p not in cur or p in seen or action not in ('create','replace') or status not in ('planned','inflight','applied','already-current','preserved'):raise ValueError('invalid operation')
            seen.add(p)
            if action=='create' and p in seen_paths:raise ValueError('creation of prior declared path disallowed')
            if action=='replace' and (p not in prior or not allow_updates):raise ValueError('replacement not authorized')
            if status in ('applied','already-current','preserved'):results.append((p,status));continue
            if status=='inflight' and action=='create' and observe(root,p,uid=uid,gid=gid)==Live('absent'):
                # Can't distinguish a never-written default from an intentional
                # deletion after a crashed write. Preserve the missing path.
                op['status']='preserved';_save(fd,state,uid,gid);results.append((p,'preserved'));continue
            op['status']='inflight';_save(fd,state,uid,gid)
            result=apply(root,p,action,prior.get(p),cur[p],blobs[cur[p].sha256],current['directories'],uid=uid,gid=gid)
            if after_apply:after_apply(p,result)
            op['status']=result;_save(fd,state,uid,gid);results.append((p,result))
        _save(fd,record(current,None,seen_paths | decl,current_boot),uid,gid)
        return {'status':'migrated','operations':results}
    finally:
        if lock is not None:os.close(lock)
        os.close(fd)
