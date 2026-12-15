#!/bin/bash
set -euo pipefail
repo=LiohMoeller/Tuxphone
soc=${2:-sdm845}
case "$soc" in sdm845|sdm670|sc7280) ;; *) exit 2 ;; esac
# Emergency quarantine: OnePlus 6 crashed into Qualcomm CrashDump Mode after
# applying OTA 20261215123516. No SDM845 publication is permitted until the
# physical-device recovery and reboot test have been explicitly approved.
# Keep this check BEFORE release metadata or artifact inspection: neither a
# new release nor a replacement signed checksum may bypass the quarantine.
if [[ "$soc" == sdm845 ]]; then
  echo 'ERROR: SDM845 OTA publication quarantined after hardware boot failure; do not publish.' >&2
  exit 78
fi
tag=ota-plasma-$soc
verify=$(realpath "$(dirname "$0")/verify-platform.sh")
cd "${1:?Specify the staged release asset directory}"
bash "$verify" "$soc"
gpgv --keyring "$PWD/public.gpg" SHA256SUMS.gpg SHA256SUMS
assets=(*.xz)
[[ ${#assets[@]} == 4 ]]
[[ "${assets[0]}" =~ ^(Tuxphone_[0-9]{14})\. ]]
stem=${BASH_REMATCH[1]}
sha256sum "$stem".{usr.raw,usr-verity.raw,usr-verity-sig.raw,efi}.xz | cmp - SHA256SUMS
sha256sum -c SHA256SUMS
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
    --title "Tuxphone Plasma Mobile · $soc OTA test" \
    --notes "Signed Plasma Mobile test channel for $soc." \
    "${assets[@]}" SHA256SUMS SHA256SUMS.gpg public.gpg
fi

# Verify what clients can actually download, pinned to the build key.
public="https://github.com/$repo/releases/download/$tag"
check=$(mktemp -d)
trap 'rm -rf "$check"; if [[ -n ${tmp:-} ]]; then rm -rf "$tmp"; fi' EXIT
for file in SHA256SUMS SHA256SUMS.gpg public.gpg; do
  curl -fsSL --proto '=https' --retry 5 --retry-all-errors "$public/$file" -o "$check/$file"
  cmp "$file" "$check/$file"
done
gpgv --keyring "$PWD/public.gpg" "$check/SHA256SUMS.gpg" "$check/SHA256SUMS"
