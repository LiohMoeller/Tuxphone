#!/usr/bin/env bash
set -euo pipefail

repo=https://github.com/LiohMoeller/Tuxphone
tag=${1:-}
if (( $# != 1 )) || [[ $tag != --check && ! $tag =~ ^oneplus6-(preview|test)-[0-9]+-[0-9]+$ ]]; then
  echo 'Usage: flash-oneplus6.sh --check | oneplus6-preview-N-M' >&2
  exit 2
fi

work=$(mktemp -d "$HOME/.tuxphone-flash.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd "$work"

if [[ $tag == --check ]]; then
  flash_uboot=n
else
  command -v python3 >/dev/null || { echo 'Install python3 for GPT validation.' >&2; exit 1; }
  read -r -p 'Flash OnePlus 6 (enchilada) U-Boot as well? [y/N] ' flash_uboot
  [[ $flash_uboot == [yYnN] || -z $flash_uboot ]] || exit 1
fi

prepare_images() {
  local index=0 part
  printf 'Preparing %s. Nothing will be written to the phone before FLASH.\n' "$tag"
  if [[ $flash_uboot == [yY] ]]; then
    echo 'U-Boot will be reinstalled on the active slot.'
  else
    echo 'Keeping the installed U-Boot.'
  fi
  echo 'Downloading the image part list and SHA-256 checksum...'
  release="$repo/releases/download/$tag"
  image=Tuxphone-OnePlus6.img
  curl -fsSL --retry 3 "$release/parts.txt" -o parts.txt
  curl -fsSL --retry 3 "$release/SHA256SUMS" -o SHA256SUMS
  mapfile -t parts < parts.txt
  (( ${#parts[@]} > 0 ))
  for part in "${parts[@]}"; do
    [[ "$part" =~ ^Tuxphone-OnePlus6\.img\.xz\.part-[0-9]{2}$ ]]
    ((++index))
    printf 'Downloading part %d of %d (%s)\n' "$index" "${#parts[@]}" "$part"
    curl -fL --progress-bar --retry 3 "$release/$part" -o "$part"
  done
  echo 'Joining image parts...'
  cat -- "${parts[@]}" > "$image.xz"
  [[ $(<SHA256SUMS) =~ ^[0-9a-f]{64}\ \ Tuxphone-OnePlus6\.img\.xz$ ]]
  echo 'Verifying image SHA-256...'
  sha256sum --strict -c SHA256SUMS
  echo 'Decompressing the image. This may take several minutes...'
  xz -dv "$image.xz"

  # Read just the primary GPT from the Android sparse image (4096-byte sectors).
  echo 'Checking the GPT and partition names...'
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
    echo 'Downloading U-Boot for OnePlus 6...'
    curl -fL --progress-bar --retry 3 "$bootloader" -o u-boot.zip
    echo 'Extracting U-Boot and verifying SHA-256...'
    unzip -j u-boot.zip binaries/u-boot-oneplus-enchilada.img
    printf '%s\n' \
      '9ecf774f90c98c607ebe60a5b128f06ad09a22eb736c7976f09cf4ac797b8ae3  u-boot-oneplus-enchilada.img' |
      sha256sum -c -
  fi
}

# Prefer exactly the command used at the terminal. Never switch clients mid-run.
fastboot=(sudo fastboot)
if ! "${fastboot[@]}" --version; then
  fastboot_bin=$(type -P fastboot) || exit 1
  [[ $fastboot_bin == /* ]] || exit 1
  fastboot=(sudo "$fastboot_bin")
  "${fastboot[@]}" --version
fi
echo 'Connect only your OnePlus 6. Stop on FAILED or if the Fastboot menu disappears.'
# Keep the interactive read and all writes on the terminal. For the safety
# checks use regular files, never a pipe, PTY or command substitution.
"${fastboot[@]}" devices >devices.txt
cat devices.txt
# Ignore blank padding only. Any other extra line makes selection ambiguous.
sed '/^[[:space:]]*$/d' devices.txt >device-lines.txt
mapfile -t devices <device-lines.txt
if (( ${#devices[@]} != 1 )) || [[ ! ${devices[0]} =~ ^([a-zA-Z0-9._-]+)[[:space:]]+fastboot[[:space:]]*$ ]]; then
  echo 'Expected exactly one Fastboot device.' >&2
  exit 1
fi
serial=${BASH_REMATCH[1]}
fastboot+=(-s "$serial")

printf 'Selected serial: %s. Check the physical model. OnePlus 6T is unsupported.\n' "$serial"
read -r -p 'Type OnePlus 6 to confirm this is a OnePlus 6 (enchilada): ' model
[[ $model == 'OnePlus 6' ]] || { echo 'Model not confirmed.' >&2; exit 1; }

# Some Fastboot versions return zero on remote failures.
check_value() {
  local key=$1 expected=$2 status=0
  "${fastboot[@]}" getvar "$key" >reply.txt 2>&1 || status=$?
  cat reply.txt
  if (( status != 0 )) || ! awk -v key="$key:" -v expected="$expected" '
    { sub(/\r$/, "") }
    /FAILED|error:/ { bad=1 }
    $1==key { count++; if (NF!=2 || $2!=expected) bad=1 }
    END { exit (bad || count!=1) }
  ' reply.txt; then
    printf 'Fastboot check failed. Expected %s: %s\n' "$key" "$expected" >&2
    exit 1
  fi
}

check_value unlocked yes
if [[ $tag == --check ]]; then
  echo 'Read-only check passed. Bootloader unlocked.'
  exit 0
fi

slot=
if [[ $flash_uboot == [yY] ]]; then
  "${fastboot[@]}" getvar current-slot
  read -r -p 'Enter the displayed current-slot (a or b), or press Enter to abort: ' slot
  [[ $slot == [ab] ]] || exit 1
fi

prepare_images
echo 'Image checks passed. Rechecking the device automatically...'
check_value unlocked yes
if [[ -n $slot ]]; then
  check_value current-slot "$slot"
fi

printf 'Verify OnePlus 6 (enchilada), serial %s. This will erase dtbo and overwrite userdata.\n' "$serial"
if [[ -n $slot ]]; then
  printf 'U-Boot target: boot_%s\n' "$slot"
fi
read -r -p 'Only with the full Fastboot menu visible, type FLASH to continue: ' confirm
[[ "$confirm" == FLASH ]]

if [[ -n $slot ]]; then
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
