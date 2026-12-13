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
cd work/base
version=$(date -u +%Y%m%d%H%M%S)
./bengalos-builder.py --version "$version" preview
mkosi -C preview --hostname tuxphone --profile "image-immutable,device-$soc,tuxphone" build
python3 - "$out/upstream.txt" <<'PYTHON'
import json, glob, sys
paths = glob.glob('preview/mkosi.output/*.manifest')
with open(sys.argv[1], 'w') as out:
    if paths:
        for pkg in json.load(open(paths[0]))['packages']:
            print(pkg['name'], pkg['version'], file=out)
    else:
        print(open('../../mobile/profile').read(), file=out)
PYTHON
cd preview/mkosi.output
# The SDM845 bootloader reads a GPT with 4096-byte sectors inside userdata.
if [[ "$soc" = sdm845 ]]; then
  sfdisk --sector-size 4096 --verify "Tuxphone_$version.raw"
  sfdisk --sector-size 4096 --json "Tuxphone_$version.raw" | python3 -c '
import json
import sys

table = json.load(sys.stdin)["partitiontable"]
if table["label"] != "gpt":
    sys.exit("Expected a GPT inside the userdata image")
for partition in table["partitions"]:
    name = partition.get("name", "")
    if len(name.encode("utf-16-le")) >= 50:
        sys.exit(f"GPT label too long for OnePlus 6 fastboot: {name!r}")
print("GPT labels are shorter than 25 UTF-16 code units.")
'
fi
for suffix in img usr.raw usr-verity.raw usr-verity-sig.raw efi; do
  file=Tuxphone_$version.$suffix
  test -s "$file" || { echo "Missing $file" >&2; ls -lh; exit 1; }
  xz -T3 -"${XZ_LEVEL:-3}" -c "$file" >"$out/$file.xz"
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
