#!/usr/bin/env bash
set -euo pipefail

tag=${1:?Pass the release tag}
[[ "$tag" =~ ^oneplus6-test-[0-9]+-[0-9]+$ ]]
command -v qemu-system-aarch64 >/dev/null || {
  echo 'Install qemu-system-aarch64 and its ARM64 UEFI firmware first.' >&2
  exit 1
}

cache=${XDG_CACHE_HOME:-"$HOME/.cache"}/tuxphone/qemu
image_dir="$cache/$tag"
if [[ ! -d "$image_dir" ]]; then
  mkdir -p "$cache"
  work=$(mktemp -d "$cache/.download.XXXXXXXX")
  trap 'rm -rf -- "$work"' EXIT
  cd "$work"
  release="https://github.com/LiohMoeller/Tuxphone/releases/download/$tag"
  archive=Tuxphone-qemu-arm64.tar
  curl -fsSL --retry 3 "$release/qemu-parts.txt" -o parts.txt
  curl -fsSL --retry 3 "$release/qemu-archive.sha256" -o qemu-archive.sha256
  mapfile -t parts < parts.txt
  (( ${#parts[@]} > 0 ))
  for part in "${parts[@]}"; do
    [[ "$part" =~ ^Tuxphone-qemu-arm64\.tar\.part-[0-9]{2}$ ]]
    curl -fsSL --retry 3 "$release/$part" -o "$part"
    cat -- "$part" >>"$archive"
    rm -- "$part"
  done
  sha256sum -c qemu-archive.sha256
  mkdir image
  tar -xf "$archive" -C image
  (cd image && sha256sum -c SHA256SUMS)
  if ! mv -T image "$image_dir"; then
    [[ -d "$image_dir" ]] || exit 1
  fi
  cd "$image_dir"
  rm -rf -- "$work"
  trap - EXIT
fi

cd "$image_dir"
sha256sum -c SHA256SUMS
exec bash start.sh
