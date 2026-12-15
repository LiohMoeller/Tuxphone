"""Audit the immutable disk and split OTA payload before they leave the builder."""
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import tempfile
import uuid
import zlib

KEY = re.compile(rb"-----BEGIN (?:OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----\s+[A-Za-z0-9+/]{16,}"
                 rb"|(?:^|[ \t\r\n])(?:sk-)?(?:ssh-(?:rsa|dss|ed25519)|ecdsa-sha2-nistp\d+)"
                 rb"(?:-cert-v01)?(?:@openssh\.com)?[ \t]+AAAA[A-Za-z0-9+/]{30,}"
                 rb"|PuTTY-User-Key-File-[23]: (?:ssh-|ecdsa-)[\w-]+\r?\n|---- BEGIN SSH2 PUBLIC KEY ----\r?\n")
BAD = re.compile(r"authorized_keys2?(?:[.~_-].*)?|ssh_host_.*key.*|id_(rsa|dsa|ecdsa|ed25519|xmss)([._-].*)?|dropbear_.*_host_key", re.I)


def check(data, path, elf=False):
    if any(token in data for token in (b"PRIVATE KEY", b"AAAA", b"PuTTY-User", b"SSH2 PUBLIC")):
        for match in KEY.finditer(data):
            # TLS libraries such as GnuTLS embed generic PEM test vectors.
            # OpenSSH formats and SSH paths are forbidden even inside ELF.
            if elf and Path(path).name.startswith("libgnutls.so.") and match[0].startswith(b"-----BEGIN ") and b"OPENSSH" not in match[0]:
                continue
            raise ValueError(f"Key material: {path}")


def scan(root):
    count = 0
    pending = [root]
    while pending:
        directory = pending.pop()
        for path in directory.iterdir():
            mode = path.lstat().st_mode
            if BAD.fullmatch(path.name) or directory.name == ".ssh":
                raise ValueError(f"SSH file: {path.relative_to(root)}")
            if stat.S_ISDIR(mode):
                pending.append(path)
            elif stat.S_ISREG(mode):
                count += 1
                with path.open("rb") as f:
                    elf = f.read(4) == b"\x7fELF"
                    f.seek(0)
                    tail = b""
                    while chunk := f.read(1024 * 1024):
                        data = tail + chunk
                        check(data, path.relative_to(root), elf)
                        tail = data[-512:]
    if not count:
        raise ValueError("Empty filesystem")


def partitions(f):
    for sector in (512, 4096):
        f.seek(sector)
        h = f.read(sector)
        if h[:8] == b"EFI PART":
            break
    else:
        raise ValueError("Missing GPT")
    lba, n, size, crc = struct.unpack_from("<QIII", h, 72)
    if not (0 < n <= 4096 and size == 128):
        raise ValueError("Invalid GPT layout")
    f.seek(lba * sector)
    table = f.read(n * size)
    if len(table) != n * size or zlib.crc32(table) != crc:
        raise ValueError("Invalid GPT CRC")
    result = {}
    for i in range(0, len(table), size):
        guid = uuid.UUID(bytes_le=table[i:i+16])
        if not guid.int:
            continue
        start, end = struct.unpack_from("<QQ", table, i+32)
        if end < start or end * sector >= os.fstat(f.fileno()).st_size:
            raise ValueError("Partition outside disk")
        result[str(guid)] = (start * sector, (end-start+1) * sector)
    if len(result) != 4 or sum(table[i:i+16] != bytes(16) for i in range(0,len(table),size)) != 4:
        raise ValueError("Expected ESP, usr and two verity partitions")
    return result


def audit(raw):
    usr = raw.with_suffix(".usr.raw")
    efi = raw.with_suffix(".efi")
    with raw.open("rb") as disk, tempfile.TemporaryDirectory() as tmp:
        parts = partitions(disk)
        esp = parts.pop("c12a7328-f81f-11d2-ba4b-00a0c93ec93b")
        # Match all split partitions by their exact bytes, independent of architecture.
        for suffix in ("usr.raw", "usr-verity.raw"):
            file = raw.with_suffix("." + suffix)
            length = file.stat().st_size
            candidates = [key for key, (_, n) in parts.items() if n == length and n > 0]
            for key in candidates:
                offset, _ = parts[key]
                if subprocess.run(["cmp", "-s", "-n", str(length), "-i", f"{offset}:0", raw, file]).returncode == 0:
                    del parts[key]
                    break
            else:
                raise ValueError(f"Split payload mismatch: {file}")
        # Verity signature metadata isn't a filesystem. Inspect both encodings
        # independently. The signed OTA manifest authenticates the split file.
        offset, size = next(iter(parts.values()))
        sig = raw.with_suffix(".usr-verity-sig.raw")
        if not (0 < sig.stat().st_size <= 16777216 and 0 < size <= 16777216):
            raise ValueError("Invalid signature size")
        disk.seek(offset)
        embedded, detached = disk.read(size), sig.read_bytes()
        check(embedded, raw)
        check(detached, sig)
        if len(embedded) != size or len(detached) != sig.stat().st_size:
            raise ValueError(f"Short read of verity metadata: {size} vs {len(detached)}")
        for fs, image, opts in (("erofs", usr, ""), ("vfat", raw, f",offset={esp[0]},sizelimit={esp[1]}")):
            subprocess.run(["mount", "-t", fs, "-o", "loop,ro,nodev,nosuid,noexec"+opts, image, tmp], check=True)
            try:
                root = Path(tmp)
                scan(root)
                if fs == "vfat":
                    kernels = list((root / "EFI/Linux").glob("*.efi"))
                    if len(kernels) != 1:
                        raise ValueError("Expected one UKI")
                    subprocess.run(["cmp", kernels[0], efi], check=True)
            finally:
                subprocess.run(["umount", tmp], check=True)
    print("SSH audit passed:", raw)


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
