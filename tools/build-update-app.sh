#!/bin/bash
# Download the separately built, immutable Tuxupdate Debian package.
set -Eeuo pipefail
trap 'rc=$?; echo "build-update-app.sh: failed at line ${LINENO}: ${BASH_COMMAND} (exit ${rc})" >&2' ERR
cd "$(dirname "$0")/.."
repo=$(sed -n 's/^repository=//p' mobile/update-app.lock)
tag=$(sed -n 's/^release_tag=//p' mobile/update-app.lock)
pin=$(sed -n 's/^commit=//p' mobile/update-app.lock)
version=$(sed -n 's/^version=//p' mobile/update-app.lock)
[[ "$repo" == "https://github.com/LiohMoeller/Tuxupdate" ]]
[[ "$tag" =~ ^v[0-9A-Za-z._-]+$ ]]
[[ "$pin" =~ ^[0-9a-f]{40}$ ]]
arch=$(dpkg --print-architecture)
case "$arch" in arm64|amd64) ;; *) echo "Unsupported update-app architecture: $arch" >&2; exit 2;; esac
# Verify that the immutable release tag still resolves to the reviewed source commit.
resolved=$(git ls-remote "$repo.git" "refs/tags/$tag^{}" "refs/tags/$tag" | awk 'NR==1 {print $1}')
[[ "$resolved" == "$pin" ]] || { echo "Release tag $tag resolves to $resolved, expected $pin" >&2; exit 1; }
asset_version="${version//\~/.}"
asset="tuxupdate_${asset_version}_${arch}.deb"
base="$repo/releases/download/$tag"
mkdir -p work/update-app-download
curl -fsSL --retry 3 "$base/SHA256SUMS" -o work/update-app-download/SHA256SUMS
curl -fsSL --retry 3 "$base/$asset" -o "work/update-app-download/$asset"
# GitHub normalizes tilde in uploaded asset names, but the manifest retains the original name.
original_asset="tuxupdate_${version}_${arch}.deb"
checksum=$(awk -v original="$original_asset" -v published="$asset" '$2 == original || $2 == published {print $1; count++} END {if (count != 1) exit 1}' work/update-app-download/SHA256SUMS)
[[ "$checksum" =~ ^[0-9a-f]{64}$ ]]
(cd work/update-app-download && printf '%s  %s\n' "$checksum" "$asset" | sha256sum -c -)
deb="$PWD/work/update-app-download/$asset"
test "$(dpkg-deb -f "$deb" Package)" = tuxupdate
test "$(dpkg-deb -f "$deb" Version)" = "$version"
test "$(dpkg-deb -f "$deb" Architecture)" = "$arch"
extra="work/base/mkosi.conf.d/mkosi.profiles/tuxphone/mkosi.extra"
mkdir -p "$extra/usr/lib/tuxphone" "$extra/etc/polkit-1/rules.d"
install -m644 "$deb" "$extra/usr/lib/tuxphone/tuxupdate.deb"
install -m644 mobile/update-app.lock "$extra/usr/lib/tuxphone/update-app.lock"
install -m644 mobile/tuxphone-sysupdate.rules "$extra/etc/polkit-1/rules.d/49-tuxphone-sysupdate.rules"
echo "Verified Tuxupdate $tag ($pin) and staged scoped sysupdate Polkit authorization for $arch."
