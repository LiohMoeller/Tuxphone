#!/bin/bash
set -euo pipefail
repo=LiohMoeller/Tuxphone
tag=ota-plasma-sdm845
cd "${1:?Specify the staged release asset directory}"
gpgv --keyring "$PWD/public.gpg" SHA256SUMS.gpg SHA256SUMS
sha256sum -c SHA256SUMS
assets=(*.xz)
for asset in "${assets[@]}"; do
  (( $(stat -c%s "$asset") < 2147483648 )) || { echo "Asset too large: $asset" >&2; exit 1; }
done
if gh release view "$tag" -R "$repo" >/dev/null; then
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  gh release download "$tag" -R "$repo" -D "$tmp" -p public.gpg -p SHA256SUMS -p SHA256SUMS.gpg
  cmp public.gpg "$tmp/public.gpg"
  gpgv --keyring "$PWD/public.gpg" "$tmp/SHA256SUMS.gpg" "$tmp/SHA256SUMS"
  version() { sed -nE 's/.*Tuxphone_([0-9]{14})\.usr\.raw\.xz$/\1/p' "$1"; }
  previous=$(version "$tmp/SHA256SUMS")
  next=$(version SHA256SUMS)
  [[ $previous =~ ^[0-9]{14}$ && $next =~ ^[0-9]{14}$ && $next > $previous ]]
  gh release upload "$tag" -R "$repo" "${assets[@]}"
  gh release upload "$tag" -R "$repo" --clobber SHA256SUMS SHA256SUMS.gpg
else
  gh release create "$tag" -R "$repo" --target "$GITHUB_SHA" --prerelease \
    --title 'Tuxphone Plasma Mobile · OnePlus 6 OTA test' \
    --notes 'Signed Plasma Mobile test channel for SDM845.' \
    "${assets[@]}" SHA256SUMS SHA256SUMS.gpg public.gpg
fi
