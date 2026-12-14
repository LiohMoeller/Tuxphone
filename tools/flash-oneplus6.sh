#!/usr/bin/env bash
set -euo pipefail

repo=https://github.com/LiohMoeller/Tuxphone
tag=${1:?Pass the OnePlus 6 release tag}
[[ "$tag" =~ ^oneplus6-(preview|test)-[0-9]+-[0-9]+$ ]]

fastboot_bin=$(command -v fastboot) || {
  echo 'Install fastboot or add Android Platform-Tools to PATH.' >&2
  exit 1
}
fastboot=(sudo "$fastboot_bin")
devices=$("${fastboot[@]}" devices)
mapfile -t serials < <(awk '$2 == "fastboot" { print $1 }' <<< "$devices")
if (( ${#serials[@]} != 1 )); then
  echo 'Connect exactly one OnePlus 6 in bootloader Fastboot.' >&2
  exit 1
fi
fastboot+=(-s "${serials[0]}")
unlock_output=$("${fastboot[@]}" getvar unlocked 2>&1) || {
  printf '%s\n' "$unlock_output" >&2
  exit 1
}
if ! grep -Eq '(^|[[:space:]])unlocked:[[:space:]]*yes[[:space:]]*$' <<< "$unlock_output"; then
  printf '%s\n' "$unlock_output" >&2
  echo 'Unlock the bootloader before installing Tuxphone.' >&2
  exit 1
fi

read -r -p 'Flash OnePlus 6 (enchilada) U-Boot as well? [y/N] ' flash_uboot
case "$flash_uboot" in
  [yY])
    slot=$("${fastboot[@]}" getvar current-slot 2>&1 |
      awk '$1 == "current-slot:" && ($2 == "a" || $2 == "b") { print $2 }')
    [[ "$slot" == a || "$slot" == b ]] || {
      echo 'Could not identify the active boot slot.' >&2
      exit 1
    }
    ;;
  ''|[nN]) ;;
  *) echo 'Enter y or n.' >&2; exit 1 ;;
esac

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
sha256sum -c SHA256SUMS
xz -d "$image.xz"

if [[ "$flash_uboot" == [yY] ]]; then
  bootloader=https://gitlab.nura.eco/tauchgang/u-boot/-/jobs/1616175/artifacts/download?file_type=archive
  curl -fsSL --retry 3 "$bootloader" -o u-boot.zip
  unzip -j u-boot.zip binaries/u-boot-oneplus-enchilada.img
  printf '%s\n' \
    '9ecf774f90c98c607ebe60a5b128f06ad09a22eb736c7976f09cf4ac797b8ae3  u-boot-oneplus-enchilada.img' |
    sha256sum -c -
  current_slot=$("${fastboot[@]}" getvar current-slot 2>&1 |
    awk '$1 == "current-slot:" && ($2 == "a" || $2 == "b") { print $2 }')
  [[ "$current_slot" == "$slot" ]] || {
    echo 'The active slot changed. Restart the installer.' >&2
    exit 1
  }
  "${fastboot[@]}" flash "boot_$slot" u-boot-oneplus-enchilada.img
fi

"${fastboot[@]}" erase dtbo
if "${fastboot[@]}" -S 100M flash userdata "$image" 2>&1 | awk '
  /Fetching super.*FAILED.*fetch:super:.*unknown command/ {
    print "Bootloader does not support reading super. Continuing with userdata."
    skipped_super_probe = 1
    fflush()
    next
  }
  skipped_super_probe && /^Failed to fetch first [0-9]+ bytes of super partition\r?$/ {
    skipped_super_probe = 0
    next
  }
  { skipped_super_probe = 0; print; fflush() }
'; then
  "${fastboot[@]}" reboot
else
  status=$?
  printf 'Flashing userdata failed (exit %s).\n' "$status" >&2
  exit "$status"
fi
 <<< "$unlock_output"; then
  printf '%s\n' "$unlock_output" >&2
  echo 'Unlock the bootloader before installing Tuxphone.' >&2
  exit 1
fi

read -r -p 'Flash OnePlus 6 (enchilada) U-Boot as well? [y/N] ' flash_uboot
case "$flash_uboot" in
  [yY])
    slot=$("${fastboot[@]}" getvar current-slot 2>&1 |
      awk '$1 == "current-slot:" && ($2 == "a" || $2 == "b") { print $2 }')
    [[ "$slot" == a || "$slot" == b ]] || {
      echo 'Could not identify the active boot slot.' >&2
      exit 1
    }
    ;;
  ''|[nN]) ;;
  *) echo 'Enter y or n.' >&2; exit 1 ;;
esac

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
sha256sum -c SHA256SUMS
xz -d "$image.xz"

if [[ "$flash_uboot" == [yY] ]]; then
  bootloader=https://gitlab.nura.eco/tauchgang/u-boot/-/jobs/1616175/artifacts/download?file_type=archive
  curl -fsSL --retry 3 "$bootloader" -o u-boot.zip
  unzip -j u-boot.zip binaries/u-boot-oneplus-enchilada.img
  printf '%s\n' \
    '9ecf774f90c98c607ebe60a5b128f06ad09a22eb736c7976f09cf4ac797b8ae3  u-boot-oneplus-enchilada.img' |
    sha256sum -c -
  current_slot=$("${fastboot[@]}" getvar current-slot 2>&1 |
    awk '$1 == "current-slot:" && ($2 == "a" || $2 == "b") { print $2 }')
  [[ "$current_slot" == "$slot" ]] || {
    echo 'The active slot changed. Restart the installer.' >&2
    exit 1
  }
  "${fastboot[@]}" flash "boot_$slot" u-boot-oneplus-enchilada.img
fi

"${fastboot[@]}" erase dtbo
if "${fastboot[@]}" -S 100M flash userdata "$image" 2>&1 | awk '
  /Fetching super.*FAILED.*fetch:super:.*unknown command/ {
    print "Bootloader does not support reading super. Continuing with userdata."
    skipped_super_probe = 1
    fflush()
    next
  }
  skipped_super_probe && /^Failed to fetch first [0-9]+ bytes of super partition\r?$/ {
    skipped_super_probe = 0
    next
  }
  { skipped_super_probe = 0; print; fflush() }
'; then
  "${fastboot[@]}" reboot
else
  status=$?
  printf 'Flashing userdata failed (exit %s).\n' "$status" >&2
  exit "$status"
fi
