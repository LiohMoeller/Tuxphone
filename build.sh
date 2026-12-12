#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
soc=${1:?Specify a profile from devices.tsv}
case "$soc" in sdm670|sdm845|sc7280) ;; *) exit 2;; esac
test "$(uname -m)" = aarch64
./prepare.sh
mkdir -p "out/$soc"
out=$PWD/out/$soc
cd work/base
version=$(date -u +%Y%m%d%H%M%S)
./bengalos-builder.py --version "$version" preview
mkosi -C preview -B --hostname tuxphone --profile "image-immutable,device-$soc,tuxphone" build
cd preview/mkosi.output
for suffix in img usr.raw usr-verity.raw usr-verity-sig.raw efi; do
  file=Tuxphone_$version.$suffix
  test -s "$file"
  xz -T2 -3 -c "$file" >"$out/$file.xz"
done
cd "$out"
xz -t ./*.xz
sha256sum *.xz >SHA256SUMS
