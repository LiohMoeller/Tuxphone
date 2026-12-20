#!/bin/bash
set -Eeuo pipefail
trap 'rc=$?; echo "build.sh: failed at line ${LINENO}: ${BASH_COMMAND} (exit ${rc})" >&2' ERR
set -x
cd "$(dirname "$0")"
if [[ -n ${TUXPHONE_RELEASE_KEYS:-} ]]; then
  export TUXPHONE_KEYRING=$(realpath "${TUXPHONE_KEYRING:?}")
fi
soc=${1:?Specify a profile from devices.tsv}
case "$soc" in sdm845|sdm670|sc7280) ;; *) echo "Unsupported phone profile: $soc" >&2; exit 2;; esac
test "$(uname -m)" = aarch64
./prepare.sh "$soc"
./tools/build-update-app.sh
if [[ -n ${TUXPHONE_RELEASE_KEYS:-} ]]; then
  ./channel.sh
  mkdir work/base/preview
  install -m600 "$TUXPHONE_RELEASE_KEYS/mkosi.key" work/base/preview/
  install -m644 "$TUXPHONE_RELEASE_KEYS/mkosi.crt" work/base/preview/
fi
mkdir -p out
mkdir "out/$soc"
out=$PWD/out/$soc
mkdir -p "$PWD/work-cache/packages"
cd work/base
version=$(date -u +%Y%m%d%H%M%S)
./bengalos-builder.py --version "$version" preview
mkosi -C preview --hostname tuxphone --profile "image-immutable,device-$soc,tuxphone" \
  --package-cache-dir="$(realpath "$out/../../work-cache/packages")" --cache-only=never build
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
python3 ../../../../tools/audit-ssh.py "Tuxphone_$version.raw"
simg2img "Tuxphone_$version.img" verified.raw
raw="Tuxphone_$version.raw"
# Sparse conversion may change the physical file length through block padding.
# Verify the GPT layout and every actual partition byte-for-byte instead of
# comparing the differently represented whole-disk files.
python3 ../../../../tools/verify-sparse.py "$raw" verified.raw
rm verified.raw
for suffix in img usr.raw usr-verity.raw usr-verity-sig.raw efi; do
  file=Tuxphone_$version.$suffix
  test -s "$file" || { echo "Missing $file" >&2; ls -lh; exit 1; }
  # Flash releases are split into parts, so use the faster XZ preset for
  # the flash image. Keep the OTA preset and its single-asset size cap.
  level=${XZ_LEVEL:-3}
  if [[ "$suffix" == img ]]; then level=${XZ_FLASH_LEVEL:-${XZ_LEVEL:-1}}; fi
  echo "Compressing $suffix (preset $level)" >&2
  time xz -T0 --memlimit-compress=1GiB -"$level" -c "$file" >"$out/$file.xz"
  stat -c '%n: %s bytes' "$out/$file.xz"
  if [[ ${TUXPHONE_FEED:-} == */ota-plasma-* && "$suffix" != img ]] &&
     (( $(stat -c%s "$out/$file.xz") >= 2147483648 )); then
    xz -T2 -9 -c "$file" >"$out/$file.xz"
    (( $(stat -c%s "$out/$file.xz") < 2147483648 )) ||
      { echo "OTA asset exceeds the GitHub Releases limit: $file.xz" >&2; exit 1; }
  fi
done
cd "$out"
version_stem=Tuxphone_$version
time xz -T0 -t ./*.xz
sha256sum upstream.txt *.xz >SHA256SUMS
if [[ -n ${TUXPHONE_RELEASE_KEYS:-} ]]; then
  # The upload runs outside the root-owned container. Keep the original keyring private.
  install -m 0644 "$TUXPHONE_KEYRING" public.gpg
  gpg --batch --local-user "${TUXPHONE_SIGNER:?}" --armor --detach-sign -o SHA256SUMS.gpg SHA256SUMS
  chmod 0644 SHA256SUMS.gpg
  gpgv --keyring "$PWD/public.gpg" SHA256SUMS.gpg SHA256SUMS
  if [[ "$TUXPHONE_FEED" == */ota-plasma-* ]]; then
    sha256sum "$version_stem".{usr.raw,usr-verity.raw,usr-verity-sig.raw,efi}.xz >OTA_SHA256SUMS
    gpg --batch --local-user "$TUXPHONE_SIGNER" --detach-sign -o OTA_SHA256SUMS.gpg OTA_SHA256SUMS
    gpgv --keyring "$PWD/public.gpg" OTA_SHA256SUMS.gpg OTA_SHA256SUMS
    chmod 644 OTA_SHA256SUMS OTA_SHA256SUMS.gpg
  fi
fi
