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
  command -v python3 >/dev/null || { echo 'Install Python 3 so the installer can check the partition table.' >&2; exit 1; }
  echo 'Tuxphone needs U-Boot to start.'
  echo 'For a first installation, press Enter to install U-Boot in the active boot slot.'
  echo 'This replaces the current boot image in that slot.'
  echo 'Choose n only if that slot already contains a compatible U-Boot.'
  read -r -p 'Install U-Boot? [Y/n] ' flash_uboot
  flash_uboot=${flash_uboot:-y}
  [[ $flash_uboot == [yYnN] ]] || { echo 'Please enter y or n. Setup cancelled.' >&2; exit 1; }
fi

prepare_images() {
  local index=0 part
  printf 'Preparing %s. Nothing will be written to the phone before FLASH.\n' "$tag"
  if [[ $flash_uboot == [yY] ]]; then
    echo 'The installer will write U-Boot to the active boot slot.'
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
  echo 'Checking the partition table and partition names...'
  python3 - "$image" <<'PY'
import struct
import sys
import zlib

def require(ok):
    if not ok:
        sys.exit("The system image or its partition table is invalid. Installation stopped.")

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
                sys.exit("A partition name exceeds the OnePlus 6 limit of 24 UTF-16 units. Installation stopped.")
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
echo 'Connect your OnePlus 6 by USB. Disconnect any other phones or tablets.'
echo 'Start the phone in Fastboot mode. If a command reports FAILED, stop before installation.'
# Keep the interactive read and all writes on the terminal. For the safety
# checks use regular files, never a pipe, PTY or command substitution.
"${fastboot[@]}" devices >devices.txt
cat devices.txt
# Ignore blank padding only. Any other extra line makes selection ambiguous.
sed '/^[[:space:]]*$/d' devices.txt >device-lines.txt
mapfile -t devices <device-lines.txt
if (( ${#devices[@]} != 1 )) || [[ ! ${devices[0]} =~ ^([a-zA-Z0-9._-]+)[[:space:]]+fastboot[[:space:]]*$ ]]; then
  echo 'Could not identify a single phone. Check the USB connection and leave only your OnePlus 6 connected in Fastboot mode.' >&2
  exit 1
fi
serial=${BASH_REMATCH[1]}
fastboot+=(-s "$serial")

printf 'Device serial number: %s\nCheck the model yourself. This installer works only with the OnePlus 6. It cannot install Tuxphone on a OnePlus 6T.\n' "$serial"
read -r -p 'Type "OnePlus 6" to confirm the model, or press Enter to cancel: ' model
[[ $model == 'OnePlus 6' ]] || { echo 'Model not confirmed. Setup cancelled.' >&2; exit 1; }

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

echo 'Checking whether the bootloader is unlocked...'
check_value unlocked yes
if [[ $tag == --check ]]; then
  echo 'The bootloader is unlocked. The check is complete. Nothing was written to the phone.'
  exit 0
fi

slot=
if [[ $flash_uboot == [yY] ]]; then
  echo 'The phone has two boot slots. Fastboot will show which one is active.'
  "${fastboot[@]}" getvar current-slot
  read -r -p 'Type the letter shown after "current-slot" (a or b), or press Enter to cancel: ' slot
  [[ $slot == [ab] ]] || { echo 'Slot not confirmed. Setup cancelled.' >&2; exit 1; }
fi

prepare_images
echo 'Image checks passed. Checking the phone again before installation...'
check_value unlocked yes
if [[ -n $slot ]]; then
  check_value current-slot "$slot"
fi

printf 'Ready to install Tuxphone on OnePlus 6 (serial %s).\n' "$serial"
echo 'Nothing has been written to your phone yet.'
echo 'Flashing will erase all your apps, photos and other data on this phone.'
echo 'The installer will erase dtbo and overwrite userdata.'
if [[ -n $slot ]]; then
  printf 'The installer will also write U-Boot to boot_%s.\n' "$slot"
fi
echo 'Press Enter without typing anything to cancel.'
printf 'To flash your phone, type FLASH in capital letters and press Enter: '
IFS= read -r confirm
[[ "$confirm" == FLASH ]] || { echo 'Installation cancelled. Nothing was written to the phone.'; exit 1; }
echo 'Installation started. Keep the USB cable connected until the phone restarts.'

if [[ -n $slot ]]; then
  "${fastboot[@]}" flash "boot_$slot" u-boot-oneplus-enchilada.img
fi

"${fastboot[@]}" erase dtbo
if "${fastboot[@]}" -S 100M flash userdata "$image"; then
  "${fastboot[@]}" reboot
  echo 'Tuxphone has been flashed. Your OnePlus 6 is starting up.'
  echo 'During the first startup, the phone may restart once more on its own.'
  echo 'Leave it switched on and wait for the setup wizard to appear.'
else
  status=$?
  printf 'Writing the system image failed (exit %s). The phone may be only partially installed. Keep it in Fastboot mode.\n' "$status" >&2
  exit "$status"
fi
