#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ -n ${TUXPHONE_RELEASE_KEYS:-} ]]; then
  export TUXPHONE_KEYRING=$(realpath "${TUXPHONE_KEYRING:?}")
fi
soc=${1:?Specify a profile from devices.tsv}
case "$soc" in sdm670|sdm845|sc7280) ;; *) exit 2;; esac
test "$(uname -m)" = aarch64
./prepare.sh
if [[ -n ${TUXPHONE_RELEASE_KEYS:-} ]]; then
  ./channel.sh
  mkdir work/base/preview
  install -m600 "$TUXPHONE_RELEASE_KEYS/mkosi.key" work/base/preview/
  install -m644 "$TUXPHONE_RELEASE_KEYS/mkosi.crt" work/base/preview/
fi
mkdir -p out
mkdir "out/$soc"
out=$PWD/out/$soc
cp work/base/mkosi.conf.d/mkosi.profiles/tuxphone/mkosi.extra/usr/share/tuxphone/upstream.txt "$out/"
cd work/base
version=$(date -u +%Y%m%d%H%M%S)
./bengalos-builder.py --version "$version" preview
mkosi -C preview --hostname tuxphone --profile "image-immutable,device-$soc,tuxphone" build
cd preview/mkosi.output
for suffix in img usr.raw usr-verity.raw usr-verity-sig.raw efi; do
  file=Tuxphone_$version.$suffix
  test -s "$file" || { echo "Missing $file" >&2; ls -lh; exit 1; }
  xz -T2 -3 -c "$file" >"$out/$file.xz"
done
cd "$out"
xz -t ./*.xz
sha256sum upstream.txt *.xz >SHA256SUMS
if [[ -n ${TUXPHONE_RELEASE_KEYS:-} ]]; then
  # The upload runs outside the root-owned container. Keep the original keyring private.
  install -m 0644 "$TUXPHONE_KEYRING" public.gpg
  gpg --batch --local-user "${TUXPHONE_SIGNER:?}" --armor --detach-sign -o SHA256SUMS.gpg SHA256SUMS
  chmod 0644 SHA256SUMS.gpg
  gpgv --keyring "$PWD/public.gpg" SHA256SUMS.gpg SHA256SUMS
fi
