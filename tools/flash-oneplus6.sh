#!/usr/bin/env bash
set -euo pipefail

repo=https://github.com/LiohMoeller/Tuxphone
tag=${1:-}
if (( $# != 1 )) || [[ $tag != --check && ! $tag =~ ^oneplus6-(preview|test)-[0-9]+-[0-9]+$ ]]; then
  echo 'Usage: flash-oneplus6.sh --check | oneplus6-preview-N-M' >&2
  exit 2
fi

# Prefer exactly the command used at the terminal. Never switch clients mid-run.
fastboot=(sudo fastboot)
if ! "${fastboot[@]}" --version; then
  fastboot_bin=$(type -P fastboot) || exit 1
  [[ $fastboot_bin == /* ]] || exit 1
  fastboot=(sudo "$fastboot_bin")
  "${fastboot[@]}" --version
fi
printf 'User PATH fastboot: %s\n' "$(type -P fastboot || echo unavailable)"
# Keep stdin and the controlling terminal for sudo. Give both output
# descriptors a terminal too, while still capturing the reply for validation.
command -v python3 >/dev/null || { echo 'Install python3 for Fastboot and GPT validation.' >&2; exit 1; }
terminal_query() {
  python3 -I -c '
import errno, os, pty, subprocess, sys, tty

master, slave = pty.openpty()
tty.setraw(slave)
with subprocess.Popen(sys.argv[1:], stdout=slave, stderr=slave) as child:
    os.close(slave)
    while True:
        try:
            chunk = os.read(master, 4096)
        except OSError as error:
            if error.errno != errno.EIO:
                raise
            break
        if not chunk:
            break
        sys.stdout.buffer.write(chunk)
    os.close(master)
    sys.exit(child.wait())
' "${fastboot[@]}" "$@"
}

read_var() {
  local name=$1 output status=0 value
  printf 'Running %s getvar %s\n' "${fastboot[*]}" "$name" >&2
  output=$(terminal_query getvar "$name") || status=$?
  printf '%s\nExit %d\n' "$output" "$status" >&2
  # Some clients report remote failures with a successful process status.
  if (( status != 0 )) || [[ $output == *FAILED* || $output == *error:* ]]; then
    return 1
  fi
  value=$(awk -v key="$name:" '
    { sub(/\r$/, "") }
    $1 == key { if (++n != 1 || NF != 2) exit 1; print $2 }
    END { if (n != 1) exit 1 }
  ' <<< "$output") || return 1
  case "$name:$value" in
    current-slot:[ab]|product:sdm845|unlocked:yes) printf '%s\n' "$value" ;;
    *) echo "Unexpected $name ($value). Require stock SDM845 Fastboot and an unlocked bootloader." >&2; return 1 ;;
  esac
}

if [[ $tag == --check ]]; then
  flash_uboot=y
else
  read -r -p 'Flash OnePlus 6 (enchilada) U-Boot as well? [y/N] ' flash_uboot
fi
case "$flash_uboot" in
  [yY]) slot=$(read_var current-slot) ;;
  ''|[nN]) ;;
  *) echo 'Enter y or n.' >&2; exit 1 ;;
esac

# The first unbound read is advisory only. Bind every subsequent operation.
devices=$(terminal_query devices)
printf '%s\n' "$devices"
mapfile -t serials < <(awk 'NF { print $1 }' <<< "$devices")
if (( ${#serials[@]} != 1 )) || [[ ! $devices =~ ^[[:space:]]*[a-zA-Z0-9._-]+[[:space:]]+fastboot[[:space:]]*$ ]]; then
  echo 'Connect exactly one OnePlus 6 in bootloader Fastboot.' >&2
  exit 1
fi
fastboot+=(-s "${serials[0]}")
read_var product >/dev/null
read_var unlocked >/dev/null

verify_slot() {
  local current_slot
  current_slot=$(read_var current-slot) || return 1
  [[ "$current_slot" == "$slot" ]] || {
    echo 'The active slot changed. Restart the installer.' >&2
    return 1
  }
}

if [[ $tag == --check ]]; then
  verify_slot
  echo 'Read-only checks passed. Verify the model and serial yourself.'
  exit 0
fi

printf 'This will erase userdata on %s. Verify that it is your OnePlus 6 (enchilada).\n' "${serials[0]}"
read -r -p 'Type FLASH to continue: ' confirm
[[ "$confirm" == FLASH ]]

work=$(mktemp -d "$HOME/.tuxphone-flash.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd "$work"
release="$repo/releases/download/$tag"
image=Tuxphone-OnePlus6.img
curl -fsSL --retry 3 "$release/parts.txt" -o parts.txt
curl -fsSL --retry 3 "$release/SHA256SUMS" -o SHA256SUMS
mapfile -t parts < parts.txt
(( ${#parts[@]} > 0 ))
for part in "${parts[@]}"; do
  [[ "$part" =~ ^Tuxphone-OnePlus6\.img\.xz\.part-[0-9]{2}$ ]]
  curl -fsSL --retry 3 "$release/$part" -o "$part"
done
cat -- "${parts[@]}" > "$image.xz"
[[ $(<SHA256SUMS) =~ ^[0-9a-f]{64}\ \ Tuxphone-OnePlus6\.img\.xz$ ]]
sha256sum --strict -c SHA256SUMS
xz -d "$image.xz"

# Read just the primary GPT from the Android sparse image (4096-byte sectors).
python3 - "$image" <<'PY'
import struct
import sys
import zlib

def require(ok):
    if not ok:
        sys.exit("Invalid sparse image or GPT. Refusing to flash.")

with open(sys.argv[1], "rb") as f:
    magic, major, _, hs, cs, bs, blocks, chunks, _ = struct.unpack("<I4H4I", f.read(28))
    require(magic == 0xed26ff3a and major == 1 and hs >= 28 and cs >= 12 and bs == 4096)
    f.seek(hs)
    data = bytearray()

    def extend(end):
        while len(data) < end:
            kind, _, count, size = struct.unpack("<2H2I", f.read(cs)[:12])
            length = count * bs
            take = min(length, end - len(data))
            require(count and kind in (0xcac1, 0xcac2, 0xcac3))
            if kind == 0xcac1:
                require(size == cs + length)
                raw = f.read(take)
                require(len(raw) == take)
                data.extend(raw)
            else:
                require(size == cs + (4 if kind == 0xcac2 else 0))
                word = f.read(4) if kind == 0xcac2 else bytes(4)
                require(len(word) == 4)
                data.extend(word * (take // 4))

    # Retain complete blocks through the table even when one RAW chunk spans it.
    extend(min(blocks * bs, 1024 * 1024))
    require(data[bs:bs+8] == b"EFI PART")
    size, crc = struct.unpack_from("<II", data, bs+12)
    require(92 <= size <= bs)
    data[bs+16:bs+20] = bytes(4)
    require(zlib.crc32(data[bs:bs+size]) == crc)
    start, count, stride, crc = struct.unpack_from("<QIII", data, bs+72)
    end = start * bs + count * stride
    require(start >= 2 and count and stride >= 128 and end <= len(data))
    table = data[start*bs:end]
    require(zlib.crc32(table) == crc)
    for offset in range(0, len(table), stride):
        if table[offset:offset+16] != bytes(16):
            name = table[offset+56:offset+128].decode("utf-16le").split("\0", 1)[0]
            if len(name.encode("utf-16le")) > 48:
                sys.exit("GPT name exceeds 24 UTF-16 units. Refusing to flash.")
PY

if [[ "$flash_uboot" == [yY] ]]; then
  bootloader="https://gitlab.nura.eco/tauchgang/u-boot/-/jobs/1616175/artifacts/download?file_type=archive"
  curl -fsSL --retry 3 "$bootloader" -o u-boot.zip
  unzip -j u-boot.zip binaries/u-boot-oneplus-enchilada.img
  printf '%s\n' \
    '9ecf774f90c98c607ebe60a5b128f06ad09a22eb736c7976f09cf4ac797b8ae3  u-boot-oneplus-enchilada.img' |
    sha256sum -c -
  verify_slot
  "${fastboot[@]}" flash "boot_$slot" u-boot-oneplus-enchilada.img
fi

"${fastboot[@]}" erase dtbo
if "${fastboot[@]}" -S 100M flash userdata "$image"; then
  "${fastboot[@]}" reboot
else
  status=$?
  printf 'Flashing userdata failed (exit %s).\n' "$status" >&2
  exit "$status"
fi
