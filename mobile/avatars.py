"""Trust only the immutable, packaged avatar catalogue during initial setup."""
import hashlib
import os
from pathlib import Path
import stat

ROOTS = (Path('/usr/share/plasma/avatars'), Path('/usr/share/pixmaps/faces'),
         Path('/usr/share/sddm/faces'))
MAX_BYTES = 8 * 1024 * 1024


def safe_file(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == 0
            and not info.st_mode & 0o022 and bool(info.st_mode & 0o004)
            and 0 < info.st_size <= MAX_BYTES)


def catalogue(roots=None):
    pictures = {}
    for root in roots if roots is not None else ROOTS:
        if not root.is_dir() or root.is_symlink():
            continue
        for path in sorted(root.rglob('*')):
            if path.suffix.lower() not in ('.png', '.jpg', '.jpeg'):
                continue
            try:
                if path.resolve(strict=True) != path or not safe_file(path.lstat()):
                    continue
            except OSError:
                continue
            key = hashlib.sha256(str(path).encode()).hexdigest()[:20]
            pictures[key] = path
    return pictures


def resolve_picture(key):
    if not isinstance(key, str):
        raise ValueError('avatar')
    if key == '':
        return None
    try:
        return catalogue()[key]
    except KeyError:
        raise ValueError('avatar') from None


def open_picture(path):
    # Root revalidates the trusted regular file; no arbitrary client filepath.
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        if not safe_file(os.fstat(fd)):
            raise ValueError('avatar')
        return fd
    except Exception:
        os.close(fd)
        raise
