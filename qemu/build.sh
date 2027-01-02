#!/bin/bash
# Run in a fresh ARM64 builder. Never read the phone release key bundle.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(uname -m)" = aarch64
project=$PWD
./prepare.sh
./tools/build-update-app.sh
# Explicit native application QA, on a dedicated disposable QEMU branch.
# Normal builds still require the immutable published lock and download.
if [[ -n ${TUXUPDATE_NATIVE_QA_SHA:-} ]]; then
  [[ ${1:-} == --ota && "$TUXUPDATE_NATIVE_QA_SHA" == ec933e529318a153abbd4046d3b2c9bfadc960ee ]]
  qa=$(mktemp -d "$project/work/tuxupdate-native-qa.XXXXXXXX")
  git init "$qa/src"
  git -C "$qa/src" fetch --depth 1 https://github.com/LiohMoeller/Tuxupdate.git "$TUXUPDATE_NATIVE_QA_SHA"
  git -C "$qa/src" checkout --detach FETCH_HEAD
  test "$(git -C "$qa/src" rev-parse HEAD)" = "$TUXUPDATE_NATIVE_QA_SHA"
  test "$(git -C "$qa/src" rev-parse HEAD^{tree})" = 5bf1c93a15dda35d40b2cfbe0f74c0310790e186
  # Diagnostic-only build on the restricted QA branch; never publication evidence.
  patch="$project/qemu/tuxupdate-native-diagnostic.patch"
  printf '%s  %s\n' 2f8e3d5ce5eac3623ddad8682b2d9259ffb3de84acb349dc7dd3ba18c6957bc8 "$patch" | sha256sum -c -
  git -C "$qa/src" apply --check "$patch"
  git -C "$qa/src" apply --index "$patch"
  git -C "$qa/src" diff --cached --check
  diagnostic_tree=$(git -C "$qa/src" write-tree)
  test "$diagnostic_tree" = 073b16a58bdbbb15df068475044dce00ee09af8e
  echo "TUXUPDATE_NATIVE_DIAGNOSTIC_TREE $diagnostic_tree"
  (cd "$qa/src" && dpkg-buildpackage -us -uc -b)
  version=$(sed -n 's/^version=//p' mobile/update-app.lock)
  arch=$(dpkg --print-architecture)
  deb="$qa/tuxupdate_${version}_${arch}.deb"
  test "$(dpkg-deb -f "$deb" Package)" = tuxupdate
  test "$(dpkg-deb -f "$deb" Version)" = "$version"
  test "$(dpkg-deb -f "$deb" Architecture)" = "$arch"
  extra=work/base/mkosi.conf.d/mkosi.profiles/tuxphone/mkosi.extra/usr/lib/tuxphone
  test -f "$extra/tuxupdate.deb"
  dpkg-deb -x "$deb" "$qa/extracted"
  install -m644 "$deb" "$extra/tuxupdate.deb"
  cmp "$deb" "$extra/tuxupdate.deb"
  printf '%s\n' "$TUXUPDATE_NATIVE_QA_SHA" >"$extra/tuxupdate-native-qa-source"
  (cd "$qa/extracted" && sha256sum usr/bin/tuxupdate usr/lib/tuxupdate/provider.py | sed 's@  usr/@  /usr/@') >"$extra/tuxupdate-native-qa.sha256"
  printf '%s %s\n' "$diagnostic_tree" "2f8e3d5ce5eac3623ddad8682b2d9259ffb3de84acb349dc7dd3ba18c6957bc8" >"$extra/tuxupdate-native-qa-diagnostic"
  sha256sum "$deb"
  echo "TUXUPDATE_NATIVE_QA_PACKAGE $TUXUPDATE_NATIVE_QA_SHA 5bf1c93a15dda35d40b2cfbe0f74c0310790e186 $version $arch"
fi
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
# The OTA gate starts with the exact real previous ext4 provisioning code.
# This fixture is only in the disposable signed QEMU base, not a phone image
# or the downloadable fresh QEMU preview. The next signed slot uses current
# Btrfs provisioning and must leave the old user's encrypted home unchanged.
account=preview/mkosi.profiles/tuxphone/mkosi.extra/usr/lib/tuxphone/account.py
homed=preview/mkosi.profiles/tuxphone/mkosi.extra/usr/lib/systemd/homed.conf.d/90-tuxphone.conf
if [[ ${1:-} == --ota ]]; then
  cp "$account" "$cache/new-account.py"
  cp "$homed" "$cache/new-homed.conf"
  git -c safe.directory="$project" -C "$project" show 24e91e516152879dd680745386783cf7888688f5:mobile/account.py > "$account"
  printf '[Home]\nDefaultFileSystemType=ext4\n' > "$homed"
  bash "$project/qemu/etcguard-fixture.sh" preview/mkosi.profiles/device-qemu 1
fi
mkosi "${mkosi_args[@]}" build
raw="$PWD/preview/mkosi.output/Tuxphone_${version}.raw"
test -s "$raw"
if [[ ${1:-} == --ota ]]; then
  python3 "$project/tools/audit-ssh.py" "$raw" --etcguard-qa
else
  python3 "$project/tools/audit-ssh.py" "$raw"
fi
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
  install -m644 "$cache/new-account.py" "$account"
  install -m644 "$cache/new-homed.conf" "$homed"
  cmp "$account" "$project/mobile/account.py"
  grep -qx 'DefaultFileSystemType=btrfs' "$homed"
  rm -rf preview/mkosi.output
  next=$(date -u +%Y%m%d%H%M%S)
  if [[ "$next" == "$version" ]]; then
    next=$(date -u -d '+1 second' +%Y%m%d%H%M%S)
  fi
  printf '%s\n' "$next" > preview/mkosi.version
  bash "$project/qemu/etcguard-fixture.sh" preview/mkosi.profiles/device-qemu 2
  mkosi "${mkosi_args[@]}" build
  python3 "$project/tools/audit-ssh.py" "preview/mkosi.output/Tuxphone_${next}.raw" --etcguard-qa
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
