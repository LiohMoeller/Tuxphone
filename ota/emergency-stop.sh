#!/bin/bash
set -euo pipefail
umask 077
soc=${1:?platform required}
case "$soc" in sdm845|sdm670|sc7280) ;; *) exit 2;; esac
repo=LiohMoeller/Tuxphone
tag=ota-plasma-$soc
verify=$(realpath "$(dirname "$0")/verify-platform.sh")
tmp=$(mktemp -d)
trap 'gpgconf --kill gpg-agent || true; rm -rf "$tmp"' EXIT
export GNUPGHOME=$tmp/keys
mkdir "$GNUPGHOME" "$tmp/check" "$tmp/archive"
cd "$tmp"
release() { local op=$1; shift; gh release "$op" "$tag" -R "$repo" "$@"; }
release download -p public.gpg -p SHA256SUMS -p SHA256SUMS.gpg
bash "$verify" "$soc"
gpgv --keyring "$PWD/public.gpg" SHA256SUMS.gpg SHA256SUMS
if grep -Eq "^[a-f0-9]{64}  OTA-STOP-$soc-[0-9]{14}$" SHA256SUMS && [[ $(wc -l <SHA256SUMS) == 1 ]]; then
  echo "Already stopped: $soc"; exit 0
fi
v=$(sed -nE 's/^[0-9a-f]{64}  Tuxphone_([0-9]{14})\.usr\.raw\.xz$/\1/p' SHA256SUMS)
[[ $v =~ ^[0-9]{14}$ ]]
printf '%s\n' "Tuxphone_$v".{usr.raw,usr-verity.raw,usr-verity-sig.raw,efi}.xz | cmp - <(cut -c67- SHA256SUMS)
archive=withdrawn-$v.sha256
release view --json assets --jq '.assets[].name' >names
for suffix in '' .gpg; do
  file=$archive$suffix
  cp "SHA256SUMS$suffix" "$file"
  if ! grep -Fxq "$file" names; then release upload "$file"; fi
  release download -p "$file" -D archive
  cmp "$file" "archive/$file"
done
# Only extract this platform's OpenPGP key, never the image signing key.
printf '%s' "$BUNDLE" | base64 -d | tar -xOf - "$soc.private" | gpg --batch --import
unset BUNDLE
signer=$(gpg --batch --show-keys --with-colons public.gpg | awk -F: '$1=="fpr" && !seen++ {print $10}')
[[ $signer =~ ^[0-9A-F]{40}$ ]]
printf '%s  OTA-STOP-%s-%s\n' "$(printf '' | sha256sum | cut -d' ' -f1)" "$soc" "$v" >SHA256SUMS
gpg --batch --yes -u "$signer" --detach-sign -o SHA256SUMS.gpg SHA256SUMS
gpgv --keyring "$PWD/public.gpg" SHA256SUMS.gpg SHA256SUMS
release upload --clobber SHA256SUMS SHA256SUMS.gpg
for f in SHA256SUMS SHA256SUMS.gpg public.gpg; do
  curl -fsSL --proto '=https' --retry 5 --retry-all-errors "https://github.com/$repo/releases/download/$tag/$f" -o "check/$f"
  cmp "$f" "check/$f"
done
gpgv --keyring "$PWD/public.gpg" check/SHA256SUMS.gpg check/SHA256SUMS
echo "Stopped $soc at $v"
