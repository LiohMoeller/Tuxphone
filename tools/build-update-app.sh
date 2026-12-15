#!/bin/bash
# Build the pinned Tuxphone Update Debian package for the image architecture.
set -Eeuo pipefail
trap 'rc=$?; echo "build-update-app.sh: failed at line ${LINENO}: ${BASH_COMMAND} (exit ${rc})" >&2' ERR
set -x
cd "$(dirname "$0")/.."
repo=https://github.com/LiohMoeller/Tuxphone-Update.git
pin=$(sed -n 's/^commit=//p' mobile/update-app.lock)
[[ "$pin" =~ ^[0-9a-f]{40}$ ]]
arch=$(dpkg --print-architecture)
case "$arch" in arm64|amd64) ;; *) echo "Unsupported update-app build architecture: $arch" >&2; exit 2;; esac
src="$PWD/work/tuxphone-update-src"
rm -rf "$src"
git clone --filter=blob:none "$repo" "$src"
git -C "$src" checkout --detach "$pin"
[[ "$(git -C "$src" rev-parse HEAD)" == "$pin" ]]
(cd "$src" && dpkg-buildpackage -us -uc -b)
deb="$PWD/work/tuxphone-update_0.1.0~alpha1_${arch}.deb"
test -s "$deb"
test "$(dpkg-deb -f "$deb" Package)" = tuxphone-update
test "$(dpkg-deb -f "$deb" Version)" = 0.1.0~alpha1
test "$(dpkg-deb -f "$deb" Architecture)" = "$arch"
mkdir -p work/base/mkosi.profiles/tuxphone/mkosi.extra/tmp
install -m644 "$deb" work/base/mkosi.profiles/tuxphone/mkosi.extra/tmp/tuxphone-update.deb
echo "Pinned Tuxphone Update $pin staged for $arch."
