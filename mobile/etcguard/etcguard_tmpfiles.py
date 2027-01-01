"""Conservatively exclude effective tmpfiles-owned paths from signed inventory."""
import fnmatch
import re
import shlex
from pathlib import PurePosixPath

# The only dynamic path roots we can establish are outside /etc.
_EXTERNAL = ('%t/', '%T/', '%S/', '%C/', '%L/', '%V/')

class ManagedPaths:
    def __init__(self,text):
        self.paths=set()
        self.all=False
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith('#'): continue
            # Do not guess the meaning of a C-escaped or ambiguous path.
            try: words=shlex.split(line,comments=False,posix=True)
            except ValueError:
                self.all=True; continue
            if len(words)<2:
                self.all=True; continue
            typ,path=words[:2]
            if '\\' in line.split(maxsplit=2)[1]:
                self.all=True; continue
            if path.startswith(_EXTERNAL): continue
            if not path.startswith('/'):
                self.all=True; continue
            if str(PurePosixPath(path))!=path or '..' in PurePosixPath(path).parts:
                self.all=True;continue
            if not (path=='/etc' or path.startswith('/etc/')):
                # A glob or specifier in the first path component could hit etc.
                first=path.split('/')[1]
                if any(c in first for c in '*?[%'+'\\'): self.all=True
                continue
            if '\\' in line.split(maxsplit=2)[1] or '%' in path:
                # Exclude the longest literal ancestor, not a guessed expansion.
                prefix=re.split(r'[%\\]',path,1)[0].rsplit('/',1)[0]
                self.paths.add(prefix or '/etc')
                continue
            if str(PurePosixPath(path))!=path or '..' in PurePosixPath(path).parts:
                self.all=True;continue
            # All command types touching an /etc path are treated as managed;
            # in particular L/L+/L? include the entire linked subtree.
            self.paths.add(path)
    def __call__(self,path):
        if self.all:return True
        parents=(path,*[str(p) for p in PurePosixPath(path).parents])
        return any(fnmatch.fnmatchcase(parent,pattern) for parent in parents for pattern in self.paths)
