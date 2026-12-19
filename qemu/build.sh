#!/bin/bash
# Run in a fresh ARM64 builder. Never read the phone release key bundle.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(uname -m)" = aarch64
project=$PWD
./prepare.sh
# The phone-only droid-juicer assertion does not apply to the generic QEMU guest.
audit=work/base/mkosi.conf.d/mkosi.profiles/tuxphone/mkosi.postinst.d/096-tuxupdate.chroot
python3 - "$audit" <<'PYTHON'
from pathlib import Path
import sys
p = Path(sys.argv[1])
s = p.read_text()
lines = [line for line in s.splitlines(keepends=True) if line.startswith("dpkg-query -W") and " droid-juicer | grep -Fx installed" in line]
assert len(lines) == 1, "Expected exactly one phone-only assertion"
p.write_text(s.replace(lines[0], ""))
PYTHON
./tools/build-update-app.sh
mkdir -p "$project/work-cache/packages"
mkosi_args=(-C preview --hostname tuxphone --profile image-immutable,device-qemu,tuxphone
  --package-cache-dir="$project/work-cache/packages")
if [[ ${1:-} == --ota ]]; then
  mkdir -p "$project/work-cache"
  cache=$(mktemp -d "$project/work-cache/qemu-incremental.XXXXXXXX")
  # The fresh, disposable cache lets auto refresh metadata for the first build
  # and reuse a consistent base for the second. Mkosi forbids never with incremental.
  mkosi_args+=(--incremental=yes --cache-directory="$cache" --cache-only=auto)
  export GNUPGHOME
  GNUPGHOME=$(mktemp -d /dev/shm/tuxphone-qemu.XXXXXXXX)
  trap 'gpgconf --kill gpg-agent || true; rm -rf "$GNUPGHOME" "$cache" "$project/work/base/preview/mkosi.key"' EXIT
  signer='Tuxphone QEMU disposable OTA'
  gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key "$signer" ed25519 sign 1d
  gpg --export "$signer" >"$GNUPGHOME/ota.gpg"
  TUXPHONE_FEED=https://tuxphone-test.invalid/feed TUXPHONE_KEYRING="$GNUPGHOME/ota.gpg" ./channel.sh
else
  # Normal previews always refresh Sid repository metadata.
  mkosi_args+=(--cache-only=never)
fi
out=$PWD/out/qemu
mkdir -p "$out"
install -Dm644 qemu/mkosi.conf work/base/mkosi.conf.d/mkosi.profiles/device-qemu/mkosi.conf
install -m644 qemu/start.sh "$out/start.sh"
cd work/base
version=$(date -u +%Y%m%d%H%M%S)
./bengalos-builder.py --version "$version" preview
mkosi "${mkosi_args[@]}" build
raw="$PWD/preview/mkosi.output/Tuxphone_${version}.raw"
test -s "$raw"
python3 "$project/tools/audit-ssh.py" "$raw"
cd "$out"
# Leave room for /home and the writable root created by systemd-repart.
disk=Tuxphone-qemu-arm64.qcow2
qemu-img convert -c -f raw -O qcow2 "$raw" "$disk"
qemu-img compare -f raw -F qcow2 "$raw" "$disk"
qemu-img resize -f qcow2 "$disk" 40G
qemu-img check -f qcow2 "$disk"
printf '%s\n' "$version" >version.txt
sha256sum "$disk" start.sh version.txt > SHA256SUMS
chmod 644 "$disk" SHA256SUMS version.txt

if [[ ${1:-} == --ota ]]; then
  cd "$project/work/base"
  rm -rf preview/mkosi.output
  next=$(date -u +%Y%m%d%H%M%S)
  if [[ "$next" == "$version" ]]; then
    next=$(date -u -d '+1 second' +%Y%m%d%H%M%S)
  fi
  printf '%s\n' "$next" > preview/mkosi.version
  mkosi "${mkosi_args[@]}" build
  python3 "$project/tools/audit-ssh.py" "preview/mkosi.output/Tuxphone_${next}.raw"
  feed=$(mktemp -d "$PWD/ota-feed.XXXXXXXX")
  for suffix in usr.raw usr-verity.raw usr-verity-sig.raw efi; do
    file=Tuxphone_$next.$suffix
    time xz -T0 --memlimit-compress=1GiB -0 -c "preview/mkosi.output/$file" >"$feed/$file.xz"
  done
  (
    cd "$feed"
    sha256sum *.xz >SHA256SUMS
    gpg --batch --local-user "$signer" --detach-sign -o SHA256SUMS.gpg SHA256SUMS
    gpgv --keyring "$GNUPGHOME/ota.gpg" SHA256SUMS.gpg SHA256SUMS
  )
  # Pass the feed to an isolated guest over a read-only block device.
  truncate -s "$(( $(du -sb "$feed" | cut -f1) + 268435456 ))" "$out/ota-feed.ext4"
  mkfs.ext4 -q -F -m 0 -d "$feed" "$out/ota-feed.ext4"
  chmod 644 "$out/ota-feed.ext4"
  printf '%s\n' "$next" >"$out/ota-version.txt"
  (cd "$out" && sha256sum ota-feed.ext4 ota-version.txt >> SHA256SUMS)
fi
