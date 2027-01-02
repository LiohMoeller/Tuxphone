"""Pure policy for a versioned TuxOS /etc migration (no live writes).

The installer/build supplies two *trusted image manifests*. Never derive the
baseline from the user's current /etc. Paths outside /etc are invalid.
"""
from dataclasses import dataclass
from pathlib import PurePosixPath
import re

_SHA = re.compile(r"[0-9a-f]{64}\Z")

@dataclass(frozen=True)
class File:
    sha256: str
    mode: int
    uid: int = 0
    gid: int = 0

    def __post_init__(self):
        if not _SHA.fullmatch(self.sha256) or not 0 <= self.mode <= 0o777 or min(self.uid,self.gid)<0:
            raise ValueError("invalid file metadata")

@dataclass(frozen=True)
class Live:
    kind: str  # absent, regular, blocked (symlink, non-regular, unsafe parent)
    file: File | None = None

    def __post_init__(self):
        if self.kind not in {"absent", "regular", "blocked"} or (self.kind == "regular") != (self.file is not None):
            raise ValueError("invalid live path state")

@dataclass(frozen=True)
class Decision:
    path: str
    action: str
    reason: str


def valid_path(path: str) -> bool:
    p = PurePosixPath(path)
    return path.startswith('/etc/') and str(p) == path and '..' not in p.parts and len(path)<=4096 and not any(ord(c)<32 or ord(c)==127 for c in path) and '\\' not in path


def plan(previous: dict[str,File] | None, current: dict[str,File], live: dict[str,Live], *, allow_updates: bool, previous_declared: set[str] | None = None) -> list[Decision]:
    """Return safe per-path decisions. None means the older image is unknown.

    `allow_updates` is only true when both version slots have a compatible
    migration journal and rollback support; initial transition is conservative.
    Every path must have an explicit live observation (including absent).
    Removed package files are deliberately never deleted automatically.
    """
    if any(not valid_path(p) for m in (previous or {},current,live,previous_declared or set()) for p in m):
        raise ValueError("invalid manifest path")
    if set(live) != set(current):
        raise ValueError("incomplete live observations")
    out=[]
    for p,new in sorted(current.items()):
        state=live[p]
        old=None if previous is None else previous.get(p)
        if state.kind=='blocked': action,reason='preserve','unsafe or nonregular path'
        elif previous is None: action,reason='preserve','unknown prior baseline; adopt manifest without writes'
        elif old is None:
            if previous_declared is not None and p in previous_declared:
                action,reason='preserve','previous image declared a nonmanaged default'
            elif state.kind=='absent': action,reason='create','new default, destination absent'
            else: action,reason='preserve','existing file, no trusted previous default'
        elif state.kind=='absent': action,reason='preserve','previously declared file intentionally absent or unknown'
        elif state.file==new: action,reason='preserve','already current'
        elif state.file!=old: action,reason='preserve','content or ownership/mode differs from previous default'
        elif allow_updates: action,reason='replace','unchanged previous default'
        else: action,reason='preserve','rollback compatibility gate not satisfied'
        out.append(Decision(p,action,reason))
    return out
