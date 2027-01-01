"""etcguard CLI for image construction and first-start migration.

Prototype: build path is required and cannot be '/', runtime expects signed
image defaults, uses protected service-managed state, never changes live files
unless explicitly invoked by the installed service. Existing stock-default replacement requires an observed verified A/B pair.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import subprocess
from etcguard_tmpfiles import ManagedPaths

from etcguard_manifest import capture
from etcguard_transaction import migrate, validate
from etcguard_boot import collect


def _write(p,data,mode):
    with p.open('xb') as f:f.write(data)
    p.chmod(mode)


def build(root,image):
    if root.resolve()==Path('/'):raise ValueError('build requires an offline image root')
    factory=root/'usr/share/factory'
    status=(factory/'var/lib/dpkg/status').read_text(encoding='utf-8')
    config=subprocess.check_output(['systemd-tmpfiles','--root='+str(root),'--cat-config'],text=True,timeout=30)
    managed=ManagedPaths(config)
    m,b,i=capture(factory,status,image_id=image,managed=managed)
    counts={}
    for entry in i:counts[entry['classification']]=counts.get(entry['classification'],0)+1
    print('ETCGUARD_BUILD '+json.dumps(counts,sort_keys=True),flush=True)
    if not m['entries']:
        # These are build-time public configuration paths, never file contents.
        print('ETCGUARD_TMPFILES_GLOBAL_EXCLUSION',managed.all,
              'ROOT_RULES',sorted(x for x in managed.paths if x in ('/','/etc')),flush=True)
        for n,line in enumerate(config.splitlines(),1):
            test=ManagedPaths(line)
            if test.all or '/etc' in test.paths:
                fields=line.split(maxsplit=2)
                print('ETCGUARD_TMPFILES_BLOCK',n,fields[:2],flush=True)
        raise ValueError('no eligible pristine defaults; inspect effective tmpfiles rules')
    dest=root/'usr/share/etcguard'
    dest.mkdir(mode=0o755,parents=False,exist_ok=False)
    defaults=dest/'defaults';defaults.mkdir(mode=0o755)
    for h,data in b.items():_write(defaults/h,data,0o644)
    _write(dest/'manifest.json',json.dumps(m,sort_keys=True,separators=(',',':')).encode(),0o644)
    # Inventory includes paths and package names only, no user file contents.
    _write(dest/'inventory.json',json.dumps(i,sort_keys=True,separators=(',',':')).encode(),0o644)


class SignedDefaults:
    """Lazy content-addressed source; no blob access on unchanged boot."""
    def __init__(self,source): self.source=source
    def __contains__(self,key):
        return bool(re.fullmatch(r'[a-f0-9]{64}',key)) and (self.source/'defaults'/key).is_file()
    def __getitem__(self,key):
        if not re.fullmatch(r'[a-f0-9]{64}',key):raise ValueError('invalid blob name')
        fd=os.open(self.source/'defaults'/key,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            with os.fdopen(fd,'rb',closefd=False) as stream:data=stream.read(1024*1024+1)
        finally:os.close(fd)
        if len(data)>1024*1024 or hashlib.sha256(data).hexdigest()!=key:raise ValueError('invalid signed blob')
        return data

def runtime(root,state,source):
    m=json.loads((source/'manifest.json').read_text())
    validate(m,0,0)
    blobs=SignedDefaults(source)
    boot=collect(m["image"])
    if boot is None: raise RuntimeError("Cannot verify the installed signed Tuxphone slot; no configuration changed")
    result=migrate(root,state,m,blobs,allow_updates=True,boot=boot,boot_required=True)
    counts={}
    for _,status in result['operations']:counts[status]=counts.get(status,0)+1
    print('ETCGUARD_RUNTIME '+result['status']+' '+json.dumps(counts,sort_keys=True))


def main():
    parser=argparse.ArgumentParser()
    subs=parser.add_subparsers(dest='cmd',required=True)
    b=subs.add_parser('build');b.add_argument('--image-root',required=True,type=Path);b.add_argument('--image-id',required=True)
    a=subs.add_parser('migrate');a.add_argument('--root',type=Path,default=Path('/'));a.add_argument('--state-dir',type=Path,default=Path('/var/lib/etcguard'));a.add_argument('--source',type=Path,default=Path('/usr/share/etcguard'))
    args=parser.parse_args()
    if args.cmd=='build':build(args.image_root,args.image_id)
    else:runtime(args.root,args.state_dir,args.source)
if __name__=='__main__':main()
