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
            # systemd accepts a final slash for directory rules. Normalize
            # only the final separators; do not silently rewrite dot segments,
            # repeated interior separators, or ambiguous/nonabsolute paths.
            path=path.rstrip('/') or '/'
            if '..' in PurePosixPath(path).parts or str(PurePosixPath(path))!=path:
                self.all=True;continue
            if any(path==r[:-1] or path.startswith(r) for r in _EXTERNAL): continue
            if not path.startswith('/') or path=='/':
                self.all=True; continue
            if not (path=='/etc' or path.startswith('/etc/')):
                # Only the first component determines whether an absolute
                # rule can overlap /etc. A static literal prefix incompatible
                # with 'etc' proves disjointness even for a root glob such as
                # /.#machine.*. Never infer disjointness from an unresolved
                # specifier or a glob whose prefix could match 'etc'.
                first=path.split('/')[1]
                if any(c in first for c in '%\\{}'):
                    self.all=True
                elif any(c in first for c in '*?['):
                    prefix=re.split(r'[*?\[]',first,1)[0]
                    if 'etc'.startswith(prefix):self.all=True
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
