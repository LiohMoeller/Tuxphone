"""Fail-closed audit for the exact root and UKI initrd nested-GPT rules."""
import configparser
import ctypes
import io
from pathlib import Path
import struct
import tempfile

RULES = "usr/lib/udev/rules.d/"
SYSTEMD = "99-systemd.rules"
STORAGE = "60-persistent-storage.rules"
RETIRED = "98-mark-subpartitions-workaround.rules"
REQUIRED = {
    SYSTEMD: (
        b'ENV{ID_PART_GPT_AUTO_ROOT_DISK_NEEDS_LOOP}!="1", GOTO="systemd_boot_disk_loop_end"',
        b'ENV{ID_CDROM}=="1", ENV{SYSTEMD_WANTS}+="systemd-loop@.service"',
        b'KERNEL!="loop*", ENV{DEVTYPE}=="partition", ENV{SYSTEMD_WANTS}+="systemd-loop@.service"',
    ),
    STORAGE: (b'ENV{DEVTYPE}=="partition", ENV{ID_PART_GPT_AUTO_ROOT_DISK_NEEDS_LOOP}=""',),
}
NEWC = (b"070701", b"070702")
ZSTD = b"\x28\xb5\x2f\xfd"
SPINNER_DIR = "usr/share/plymouth/themes/spinner/"
SPINNER_FILES = {"etc/plymouth/plymouthd.conf", SPINNER_DIR + "spinner.plymouth"} | {
    SPINNER_DIR + f"{prefix}-{i:04}.png"
    for prefix, count in (("throbber", 30), ("animation", 36))
    for i in range(1, count + 1)
}


def validate(rules):
    if RETIRED in rules:
        raise ValueError("Retired nested-GPT workaround present")
    for name, required in REQUIRED.items():
        lines = rules.get(name, b"").splitlines()
        if any(line not in lines for line in required):
            raise ValueError(f"Missing upstream nested-GPT rule in {name}")


def audit_root(directory):
    rules = {}
    for name in (SYSTEMD, STORAGE, RETIRED):
        path = directory / name
        if path.exists() or path.is_symlink():
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Unexpected udev rule file: {path}")
            rules[name] = path.read_bytes()
    validate(rules)


def exact(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("Truncated initrd CPIO archive")
    return data


def scan_cpio(stream, rules, allow_next_frame=False, spinner=None):
    """Consume all newc archives and padding; reject duplicate rule paths."""
    archives = 0
    while True:
        first = stream.read(1)
        while first == b"\0":
            first = stream.read(1)
        if not first:
            break
        magic = first + exact(stream, 5)
        if allow_next_frame and magic.startswith(ZSTD):
            stream.seek(-6, io.SEEK_CUR)
            break
        while True:
            if magic not in NEWC:
                raise ValueError(f"Unexpected CPIO header: {magic!r}")
            header = exact(stream, 104)
            fields = [int(header[i:i+8], 16) for i in range(0, 104, 8)]
            size, namesize = fields[6], fields[11]
            if not 1 <= namesize <= 65536:
                raise ValueError("Invalid CPIO path size")
            raw_name = exact(stream, namesize)
            if not raw_name.endswith(b"\0"):
                raise ValueError("Unterminated CPIO path")
            name = raw_name[:-1].decode("utf-8").removeprefix("./").lstrip("/")
            exact(stream, (-110-namesize) % 4)
            if name == "TRAILER!!!":
                if size:
                    raise ValueError("Invalid CPIO trailer")
                archives += 1
                break
            rule_name = name.removeprefix("usr/")
            if rule_name.startswith("lib/udev/rules.d/") and rule_name.split("/")[-1] in (SYSTEMD, STORAGE, RETIRED):
                short = rule_name.split("/")[-1]
                if short in rules or size > 1024*1024:
                    raise ValueError(f"Duplicate or excessive initrd rule: {name}")
                rules[short] = exact(stream, size)
            elif spinner is not None and name in SPINNER_FILES:
                if name in spinner or not 0 < size <= 1024*1024:
                    raise ValueError(f"Duplicate or invalid spinner asset: {name}")
                spinner[name] = exact(stream, size)
            else:
                # Stream bytes rather than assuming an unchecked seek remained
                # inside the archive, including a final file near EOF.
                remaining = size
                while remaining:
                    chunk = min(remaining, 1024*1024)
                    exact(stream, chunk)
                    remaining -= chunk
            exact(stream, (-size) % 4)
            magic = exact(stream, 6)
    if not archives:
        raise ValueError("No initrd CPIO archive")


class InBuffer(ctypes.Structure):
    _fields_ = [("src", ctypes.c_void_p), ("size", ctypes.c_size_t), ("pos", ctypes.c_size_t)]


class OutBuffer(ctypes.Structure):
    _fields_ = [("dst", ctypes.c_void_p), ("size", ctypes.c_size_t), ("pos", ctypes.c_size_t)]


def zstd_frame(data, out):
    """Decode exactly one Zstd frame; later raw CPIO/frames must be audited too."""
    z = ctypes.CDLL("libzstd.so.1")
    z.ZSTD_findFrameCompressedSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    z.ZSTD_findFrameCompressedSize.restype = ctypes.c_size_t
    z.ZSTD_isError.argtypes = [ctypes.c_size_t]
    z.ZSTD_isError.restype = ctypes.c_uint
    z.ZSTD_createDStream.restype = ctypes.c_void_p
    z.ZSTD_initDStream.argtypes = [ctypes.c_void_p]
    z.ZSTD_initDStream.restype = ctypes.c_size_t
    z.ZSTD_decompressStream.argtypes = [ctypes.c_void_p, ctypes.POINTER(OutBuffer), ctypes.POINTER(InBuffer)]
    z.ZSTD_decompressStream.restype = ctypes.c_size_t
    z.ZSTD_freeDStream.argtypes = [ctypes.c_void_p]
    z.ZSTD_freeDStream.restype = ctypes.c_size_t

    def checked(value):
        if z.ZSTD_isError(value):
            raise ValueError("Invalid initrd Zstd frame")
        return value

    length = checked(z.ZSTD_findFrameCompressedSize(data, len(data)))
    if not 0 < length <= len(data):
        raise ValueError("Unexpected Zstd frame size")
    src = ctypes.c_char_p(data)
    inp = InBuffer(ctypes.cast(src, ctypes.c_void_p), length, 0)
    buffer = ctypes.create_string_buffer(1024*1024)
    stream = z.ZSTD_createDStream()
    if not stream:
        raise MemoryError("Cannot allocate initrd decoder")
    try:
        checked(z.ZSTD_initDStream(stream))
        total = 0
        while True:
            before = inp.pos
            output = OutBuffer(ctypes.cast(buffer, ctypes.c_void_p), len(buffer), 0)
            remaining = checked(z.ZSTD_decompressStream(stream, ctypes.byref(output), ctypes.byref(inp)))
            total += output.pos
            if total > 4*1024**3:
                raise ValueError("Excessive decoded initrd size")
            out.write(buffer.raw[:output.pos])
            if remaining == 0:
                break
            if inp.pos == before and not output.pos:
                raise ValueError("Truncated Zstd data")
        if inp.pos != length:
            raise ValueError("Incomplete Zstd frame")
    finally:
        z.ZSTD_freeDStream(stream)
    return length


def initrd_rules(data, spinner=None):
    rules = {}
    while data:
        data = data.lstrip(b"\0")
        if not data:
            break
        if data.startswith(ZSTD):
            # Keep memory use bounded; each decoded frame is read once.
            with tempfile.SpooledTemporaryFile(max_size=1024*1024) as stream:
                consumed = zstd_frame(data, stream)
                stream.seek(0)
                scan_cpio(stream, rules, spinner=spinner)
            data = data[consumed:]
        elif data[:6] in NEWC:
            # UKIs may have early raw CPIO archives before a compressed
            # frame, or appended raw archives after it. Audit them all.
            stream = io.BytesIO(data)
            scan_cpio(stream, rules, allow_next_frame=True, spinner=spinner)
            data = data[stream.tell():]
        else:
            raise ValueError("Unknown UKI initrd archive format")
    return rules


def validate_spinner(files):
    if set(files) != SPINNER_FILES:
        raise ValueError("Missing Tuxphone spinner configuration or animation frames")
    conf = files["etc/plymouth/plymouthd.conf"].decode()
    settings = configparser.ConfigParser(interpolation=None)
    settings.read_string(conf)
    if (settings.get("Daemon", "Theme", fallback="") != "spinner"
            or [line for line in conf.splitlines() if line.strip().lower().startswith("theme=")] != ["Theme=spinner"]):
        raise ValueError("UKI initrd does not select the Tuxphone spinner")
    theme = files[SPINNER_DIR + "spinner.plymouth"].splitlines()
    if b"ModuleName=two-step" not in theme:
        raise ValueError("Missing two-step Plymouth spinner theme")
    for name, data in files.items():
        if name.endswith(".png") and (data[:8] != b"\x89PNG\r\n\x1a\n"
                                    or data[12:16] != b"IHDR"
                                    or data[16:24] != struct.pack(">II", 144, 144)):
            raise ValueError(f"Unexpected Tuxphone spinner frame: {name}")


def audit_uki(image, require_spinner=False):
    data = image.read_bytes()
    if data[:2] != b"MZ":
        raise ValueError("Not a PE boot image")
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    if data[pe:pe+4] != b"PE\0\0":
        raise ValueError("Missing UKI PE signature")
    count, optional = struct.unpack_from("<H", data, pe+6)[0], struct.unpack_from("<H", data, pe+20)[0]
    start = pe+24+optional
    matches = []
    for i in range(count):
        section = start+40*i
        if data[section:section+8].rstrip(b"\0") == b".initrd":
            vsize, _, size, offset = struct.unpack_from("<IIII", data, section+8)
            if not 0 < vsize <= size or offset+vsize > len(data):
                raise ValueError("Invalid UKI initrd section")
            matches.append(data[offset:offset+vsize])
    if len(matches) != 1:
        raise ValueError("Missing or repeated UKI initrd")
    spinner = {} if require_spinner else None
    validate(initrd_rules(matches[0], spinner=spinner))
    if require_spinner:
        validate_spinner(spinner)
        print("Actual UKI: Tuxphone spinner theme and 66 custom-size animation frames verified")
