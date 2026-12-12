#!/bin/bash
set -euo pipefail
case "$1" in sdm845|sdm670|sc7280) ;; *) exit 2;; esac
repo=LiohMoeller/Tuxphone
tag=ota-$1
cd "out/$1"
gpgv --keyring "$PWD/public.gpg" SHA256SUMS.gpg SHA256SUMS
sha256sum -c SHA256SUMS
for f in *.xz; do
  (( $(stat -c%s "$f") < 2147483648 )) || { echo "Asset too large: $f"; exit 1; }
done
if gh release view "$tag" -R "$repo" >/dev/null; then
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  gh release download "$tag" -R "$repo" -D "$tmp" -p public.gpg -p SHA256SUMS -p SHA256SUMS.gpg
  cmp public.gpg "$tmp/public.gpg"
  gpgv --keyring "$PWD/public.gpg" "$tmp/SHA256SUMS.gpg" "$tmp/SHA256SUMS"
  version() { sed -nE 's/.*Tuxphone_([0-9]{14})\.img\.xz$/\1/p' "$1"; }
  [[ $(version SHA256SUMS) > $(version "$tmp/SHA256SUMS") ]] || exit 1
  gh release upload "$tag" -R "$repo" *.xz
  gh release upload "$tag" -R "$repo" --clobber upstream.txt
  gh release upload "$tag" -R "$repo" --clobber SHA256SUMS SHA256SUMS.gpg
else
  gh release create "$tag" -R "$repo" --target "$GITHUB_SHA" --prerelease \
    --title "Tuxphone $1 · Testkanal" --notes 'Experimentell. Nur Dateien aus der aktuellen signierten SHA256SUMS verwenden. Keine Hardwarefreigabe.' \
    *.xz SHA256SUMS SHA256SUMS.gpg upstream.txt public.gpg
fi
