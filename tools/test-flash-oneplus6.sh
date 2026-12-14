#!/usr/bin/env bash
# Offline regression suite. Fake sudo never executes fastboot.
set -euo pipefail
installer=$(realpath "$(dirname "$0")/flash-oneplus6.sh")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
cp "$installer" flash.sh

mkdir mock
cat >mock/sudo <<'EOF'
#!/bin/bash
echo "$*" >>"$LOG"
[[ $1 == fastboot ]] || exit 90
shift
bound=no
if [[ $1 == -s ]]; then
 [[ $2 == 1fdb00b0 ]] || exit 91
 bound=yes
 shift 2
fi
case "$*" in
--version) echo 'fastboot version test';;
devices)
 case $CASE in
  none) printf '\n \t\r\n';;
  check) printf '1fdb00b0\t fastboot\n\n';;
  checkb) printf '\r\n1fdb00b0\t fastboot\r\n \t\r\n';;
  multi) printf '1fdb00b0 fastboot\n\nother fastboot\n';;
  unexpected) printf '1fdb00b0 fastboot\nunexpected output\n';;
  offline) printf '1fdb00b0 offline\n';;
  *) echo '1fdb00b0 fastboot';;
 esac;;
'getvar current-slot')
 [[ $bound == no && /dev/fd/2 -ef /dev/fd/8 ]] || exit 93
 [[ $CASE != remote ]] || { echo 'FAILED' >&2; exit 1; }
 printf 'current-slot: %s\n' "$SLOT" >&2;;
'getvar product getvar unlocked'|'getvar product getvar unlocked getvar current-slot')
 [[ $bound == yes && -f /dev/fd/2 ]] || exit 94
 echo "product: ${PRODUCT:-sdm845}"
 echo "unlocked: ${LOCK:-yes}"
 [[ $# == 6 ]] || exit 0
 case $CASE in
 missing) exit 0;;
 zero) echo "FAILED (remote: 'GetVar Variable Not found')"; echo 'current-slot: a';;
 bad) echo 'current-slot: c';;
 duplicate) echo 'current-slot: a'; echo 'current-slot: b';;
 changed) if [[ $bound == yes ]]; then echo 'current-slot: b'; else echo 'current-slot: a'; fi;;
 *) printf 'current-slot: %s\r\nFinished. Total time: 0.002s\n' "$SLOT" >&2;;
 esac;;
'flash boot_'*|'erase dtbo'|reboot) [[ $bound == yes ]];;
'-S 100M flash userdata Tuxphone-OnePlus6.img') [[ $CASE != failwrite ]];;
*) exit 92;;
esac
EOF
cat >mock/sha256sum <<'EOF'
#!/bin/bash
if [[ $* == '-c -' && $CASE != corruptboot ]]; then
 grep -Fx '9ecf774f90c98c607ebe60a5b128f06ad09a22eb736c7976f09cf4ac797b8ae3  u-boot-oneplus-enchilada.img' && test -s u-boot-oneplus-enchilada.img
else
 exec /usr/bin/sha256sum "$@"
fi
EOF
cat >mock/curl <<'EOF'
#!/bin/bash
cp "$FIX/${!#}" "${!#}"
EOF
cat >test.py <<'EOF'
import os, struct, zlib, zipfile, hashlib, lzma, subprocess
from pathlib import Path

d = Path.cwd()
name = "Tuxphone-OnePlus6.img.xz"
part = name + ".part-00"
Path("parts.txt").write_text(part + "\n")
with zipfile.ZipFile("u-boot.zip", "w") as z:
    z.writestr("binaries/u-boot-oneplus-enchilada.img", b"test")
for (
    c
) in "a b check checkb locked remote zero bad duplicate changed multi wrong cancel skip corrupt corruptboot long failwrite invalid missing mistyped empty illegal none unexpected offline".split():
    t = bytearray(16384)
    t[0] = 1
    n = ("x" * (25 if c == "long" else 24)).encode("utf-16le")
    t[56 : 56 + len(n)] = n
    h = bytearray(4096)
    h[:8] = b"EFI PART"
    struct.pack_into("<I", h, 12, 92)
    struct.pack_into("<QIII", h, 72, 2, 128, 128, zlib.crc32(t))
    struct.pack_into("<I", h, 16, zlib.crc32(h[:92]))
    raw = bytes(4096) + h + t
    x = lzma.compress(
        struct.pack("<I4H4I", 0xED26FF3A, 1, 0, 28, 12, 4096, 6, 1, 0)
        + struct.pack("<2H2I", 0xCAC1, 0, 6, len(raw) + 12)
        + raw
    )
    Path(part).write_bytes(x)
    Path("SHA256SUMS").write_text(
        hashlib.sha256(x if c != "corrupt" else b"").hexdigest() + "  " + name + "\n"
    )
    Path("log").write_text("")
    slot = "b" if c in ["b", "checkb"] else "a"
    r = subprocess.run(
        [
            "bash",
            "-c", 'exec bash flash.sh "$1" 8>&2', "test",
            (
                "--check"
                if c.startswith("check")
                else "bad" if c == "invalid" else "oneplus6-preview-68-1"
            ),
        ],
        env=dict(
            os.environ,
            HOME=str(d),
            FIX=str(d),
            LOG=str(d / "log"),
            CASE=c,
            SLOT=slot,
            PATH=str(d / "mock") + ":/usr/bin",
            LOCK="no" if c == "locked" else "yes",
            PRODUCT="wrong" if c == "wrong" else "sdm845",
        ),
        input=(
            "n\nFLASH\n" if c == "skip" else
            ("" if c.startswith("check") else "y\n")
            + {"mistyped": "b", "empty": "", "illegal": "c"}.get(c, slot)
            + ("\nNO\n" if c == "cancel" else "\nFLASH\n")
        ),
        capture_output=True,
        text=True,
    )
    log = Path("log").read_text().splitlines()
    writes = [
        i for i in log if any(w in i.split() for w in ["erase", "flash", "reboot"])
    ]
    expected = []
    if c in ["a", "b", "skip", "failwrite"]:
        expected = (
            ["flash boot_" + slot + " u-boot-oneplus-enchilada.img"]
            if c != "skip"
            else []
        )
        expected += ["erase dtbo", "-S 100M flash userdata Tuxphone-OnePlus6.img"]
        if c != "failwrite":
            expected += ["reboot"]
    assert writes == ["fastboot -s 1fdb00b0 " + i for i in expected] and (
        r.returncode == 0
    ) == (c in ["a", "b", "check", "checkb", "skip"]), (c, log, r)
    if c in ["none", "multi", "unexpected", "offline"]:
        assert log[-1] == "fastboot devices", (c, log)
    if c.startswith("check"):
        assert log[1] == "fastboot getvar current-slot" and len(log) == 4
    print(c, "PASS")
EOF
chmod +x mock/*
python3 test.py
