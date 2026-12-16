#!/bin/bash
set -euo pipefail
repo=LiohMoeller/Tuxphone
soc=${2:-sdm845}
case "$soc" in sdm845|sdm670|sc7280) ;; *) exit 2 ;; esac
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
  # A stopped channel can only advance via a newer manual promotion.
  stopped=false
  if grep -q '  OTA-STOP-' "$tmp/SHA256SUMS"; then
    previous=$(sed -nE "s/^[0-9a-f]{64}  OTA-STOP-$soc-([0-9]{14})$/\\1/p" "$tmp/SHA256SUMS")
    [[ $previous =~ ^[0-9]{14}$ ]]
    printf '%s  OTA-STOP-%s-%s\n' "$(printf '' | sha256sum | cut -d' ' -f1)" "$soc" "$previous" | cmp - "$tmp/SHA256SUMS"
    stopped=true
  else
    previous=$(version "$tmp/SHA256SUMS")
  fi
  next=$(version SHA256SUMS)
  [[ $previous =~ ^[0-9]{14}$ && $next =~ ^[0-9]{14}$ ]]
  if [[ $stopped == true ]]; then
    [[ ${GITHUB_EVENT_NAME:-} == workflow_dispatch && $next > $previous ]] ||
      { echo "::error::Stopped $soc requires manual promotion newer than $previous"; exit 1; }
    gh release download "$tag" -R "$repo" -D "$tmp" -p "withdrawn-$previous.sha256" -p "withdrawn-$previous.sha256.gpg"
    archive="$tmp/withdrawn-$previous.sha256"
    gpgv --keyring "$PWD/public.gpg" "$archive.gpg" "$archive"
    [[ $(version "$archive") == "$previous" ]]
  fi
  if [[ $next == "$previous" ]]; then
    # Read-only retry after partial matrix success.
    cmp SHA256SUMS "$tmp/SHA256SUMS"
    cmp SHA256SUMS.gpg "$tmp/SHA256SUMS.gpg"
  else
    [[ $next > $previous ]]
    gh release upload "$tag" -R "$repo" "${assets[@]}"
    gh release upload "$tag" -R "$repo" --clobber SHA256SUMS SHA256SUMS.gpg
  fi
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
