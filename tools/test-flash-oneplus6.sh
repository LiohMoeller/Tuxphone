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
 [[ $2 == "$SERIAL" ]] || exit 91
 bound=yes
 shift 2
fi
case "$*" in
--version) echo 'fastboot version test';;
devices)
 case $CASE in
  none) printf '\n \t\r\n';;
  check) printf '%s\t fastboot\n\n' "$SERIAL";;
  checkb) printf '\r\n%s\t fastboot\r\n \t\r\n' "$SERIAL";;
  multi) printf '%s fastboot\n\nother fastboot\n' "$SERIAL";;
  unexpected) printf '%s fastboot\nunexpected output\n' "$SERIAL";;
  offline) echo "$SERIAL offline";;
  *) echo "$SERIAL fastboot";;
 esac;;
'getvar unlocked')
 [[ $bound == yes ]] || exit 94
 case $CASE in
  unlockerror) echo "FAILED (remote: 'unknown command')";;
  absent) exit 0;;
  repeated) echo 'unlocked: no';;
  nonzero) echo 'unlocked: yes'; exit 1;;
 esac
 echo "unlocked: ${LOCK:-yes}" >&2;;
'getvar current-slot')
 [[ $bound == yes ]] || exit 93
 if [[ /dev/fd/2 -ef /dev/fd/8 ]]; then
  [[ $CASE != remote ]] || { echo 'FAILED' >&2; exit 1; }
  echo "current-slot: $SLOT" >&2
  exit 0
 fi
 case $CASE in
 missing) exit 0;;
 zero) echo "FAILED (remote: 'GetVar Variable Not found')"; echo 'current-slot: a';;
 bad) echo 'current-slot: c';;
 duplicate) echo 'current-slot: a'; echo 'current-slot: b';;
 changed) echo 'current-slot: b';;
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
echo "download ${!#}" >>"$LOG"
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
) in "a b check checkb locked remote zero bad duplicate changed multi wrong cancel skip corrupt corruptboot long failwrite invalid missing mistyped empty illegal none unexpected offline unlockerror absent repeated nonzero blankmodel skiplocked defaultA defaultB upperN invalidchoice lowercase blankconfirm padded".split():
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
    slot = "b" if c in ["b", "checkb", "defaultB"] else "a"
    serial = "Test-001" if c in ["b", "checkb", "skip"] else "abcdef12"
    skip = c in ["skip", "skiplocked", "upperN"]
    choice = {"defaultA": "", "defaultB": "", "upperN": "N", "invalidchoice": "x"}.get(c, "n" if skip else "y")
    model = {"wrong": "OnePlus 6T", "blankmodel": ""}.get(c, "OnePlus 6")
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
            LOCK="no" if c in ["locked", "skiplocked"] else "yes",
            SERIAL=serial,
        ),
        input=(
            ("" if c.startswith("check") else choice + "\n")
            + model + "\n"
            + ("" if skip else {"mistyped": "b", "empty": "", "illegal": "c"}.get(c, slot) + "\n")
            + {"cancel": "NO\n", "lowercase": "flash\n", "blankconfirm": "\n", "padded": " FLASH \n"}.get(c, "FLASH\n")
        ),
        capture_output=True,
        text=True,
    )
    if c in ["a", "skip", "cancel", "lowercase", "blankconfirm", "padded"]:
        assert r.stdout.index("Nothing has been written to your phone yet.") < r.stdout.index("type FLASH in capital letters and press Enter")
    if c in ["a", "skip"]:
        assert "Downloading part 1 of 1" in r.stdout
        assert ("Downloading U-Boot" in r.stdout) == (c == "a")
        assert "Image checks passed" in r.stdout
    if c in ["corrupt", "corruptboot", "long", "check", "checkb"]:
        assert "Image checks passed" not in r.stdout
    flashed = c in ["a", "b", "skip", "defaultA", "defaultB", "upperN"]
    assert ("wait for the setup wizard" in r.stdout) == flashed, (c, r.stdout)
    log = Path("log").read_text().splitlines()
    writes = [
        i for i in log if any(w in i.split() for w in ["erase", "flash", "reboot"])
    ]
    expected = []
    if c in ["a", "b", "skip", "failwrite", "defaultA", "defaultB", "upperN"]:
        expected = (
            ["flash boot_" + slot + " u-boot-oneplus-enchilada.img"]
            if not skip
            else []
        )
        expected += ["erase dtbo", "-S 100M flash userdata Tuxphone-OnePlus6.img"]
        if c != "failwrite":
            expected += ["reboot"]
    assert writes == [f"fastboot -s {serial} " + i for i in expected] and (
        r.returncode == 0
    ) == (c in ["a", "b", "check", "checkb", "skip", "defaultA", "defaultB", "upperN"]), (c, log, r)
    if c in ["none", "multi", "unexpected", "offline"]:
        assert log[-1] == "fastboot devices", (c, log)
    assert not any("product" in line for line in log)
    if c in ["wrong", "blankmodel"]:
        assert log[-1] == "fastboot devices"
    queries = [line for line in log if "getvar" in line]
    unlock = f"fastboot -s {serial} getvar unlocked"
    if c.startswith("check") or c == "skiplocked":
        assert queries == [unlock] and not any(i.startswith("download ") for i in log)
    if c == "invalidchoice":
        assert not log
    if c in ["skip", "upperN"]:
        assert queries == [unlock, unlock]
    if c in ["empty", "illegal", "remote"]:
        assert not any(i.startswith("download ") for i in log)
    if c in ["a", "b", "defaultA", "defaultB"]:
        read_slot = f"fastboot -s {serial} getvar current-slot"
        assert queries == [unlock, read_slot, unlock, read_slot], log
        assert log.index(read_slot) < log.index("download parts.txt")
        assert log.index("download u-boot.zip") < log.index(read_slot, log.index(read_slot) + 1)
    print(c, "PASS")
EOF
chmod +x mock/*
python3 test.py
