#!/usr/bin/python3
"""Migrate the old shipped default on the existing ESP after an OTA."""
from pathlib import Path
import os
import stat
import subprocess
import tempfile

OLD = b"# Wait a bit so we can select debug entries\ntimeout 1\n"
NEW = b"# Wait a bit so we can select debug entries\ntimeout 5\n"
ESP = Path("/boot")
STAMP = Path("/var/lib/tuxphone/boot-menu-default-v1")


def replace_atomic(path, data):
    # Keep temporary data on the same filesystem as the target. A failed
    # write must leave the existing boot configuration intact.
    fd, name = tempfile.mkstemp(prefix=".tuxphone-", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temp.unlink(missing_ok=True)


def migrate(esp, stamp):
    if stamp.exists():
        return "already checked"
    path = esp / "loader" / "loader.conf"
    if path.parent.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
        raise RuntimeError("Not a regular loader configuration on the ESP")
    original = path.read_bytes()
    if original == OLD:
        # Refuse to replace a configuration edited concurrently.
        if path.read_bytes() != original:
            raise RuntimeError("Loader configuration changed during migration")
        replace_atomic(path, NEW)
        result = "old shipped default migrated to five seconds"
    else:
        # Fresh-image defaults and all other/admin-edited configurations
        # are deliberately left untouched. Never force EFI variables.
        result = "loader configuration left untouched"
    stamp.parent.mkdir(parents=True, exist_ok=True)
    replace_atomic(stamp, (result + "\n").encode("utf-8"))
    return result


def writable_esp_mount(output, device):
    # systemd's automount can be stacked under the active VFAT mount.
    # Match the actual loader file's device ID, not the number of rows
    # returned by findmnt. Reject a different or read-only filesystem.
    rows = [line.split() for line in output.splitlines() if line.strip()]
    matches = [row for row in rows if len(row) == 4 and row[3] == device]
    return len(matches) == 1 and matches[0][:2] == [str(ESP), "vfat"] and (
        "rw" in matches[0][2].split(",") and "ro" not in matches[0][2].split(",")
    )


def main():
    if STAMP.exists():
        return
    detected = subprocess.check_output(["bootctl", "--print-esp-path"], text=True).strip()
    if detected != str(ESP):
        raise RuntimeError(f"Unexpected ESP path: {detected}")
    # bootctl resolves the ESP, and findmnt confirms this is a writable
    # FAT filesystem, never the root filesystem or an unmounted directory.
    path = ESP / "loader/loader.conf"
    if path.parent.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
        raise RuntimeError("Not a regular loader configuration on the ESP")
    dev = path.stat().st_dev
    device = f"{os.major(dev)}:{os.minor(dev)}"
    filesystem = subprocess.check_output(
        ["findmnt", "--raw", "--noheadings", "--target", str(path),
         "-o", "TARGET,FSTYPE,OPTIONS,MAJ:MIN"],
        text=True,
    )
    if not writable_esp_mount(filesystem, device) or os.statvfs(path).f_flag & os.ST_RDONLY:
        raise RuntimeError(f"ESP is not a writable FAT mount (device {device}): {filesystem.strip()}")
    print(migrate(ESP, STAMP), flush=True)


if __name__ == "__main__":
    main()
