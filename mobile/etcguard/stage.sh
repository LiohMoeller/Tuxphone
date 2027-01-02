#!/bin/sh
set -eu
src=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
profile=${1:?Immutable mkosi profile required}
test "$(basename "$profile")" = image-immutable
test -f "$profile/mkosi.finalize"
grep -Fxq 'mv "$BUILDROOT/var/lib/dpkg" "$BUILDROOT/usr/share/factory/var/lib/dpkg"' "$profile/mkosi.finalize"
test "$(grep -c 'etcguard.pyz' "$profile/mkosi.finalize")" = 0
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for file in conffile_policy etcguard_apply etcguard_manifest etcguard_transaction etcguard_boot etcguard_tmpfiles; do
    cp "$src/$file.py" "$tmp/"
done
cp "$src/etcguard_cli.py" "$tmp/__main__.py"
install -d "$profile/mkosi.extra/usr/lib/etcguard" "$profile/mkosi.extra/usr/lib/systemd/system"
python3 -m zipapp "$tmp" -o "$profile/mkosi.extra/usr/lib/etcguard/etcguard.pyz"
install -m644 "$src/tuxphone-etcguard.service" "$profile/mkosi.extra/usr/lib/systemd/system/"
# Existing mkosi finalize owns the factory snapshot; extend it only afterwards.
cat >> "$profile/mkosi.finalize" <<'HOOK'

# Etcguard captures only pristine package defaults from the signed factory.
python3 -I "$BUILDROOT/usr/lib/etcguard/etcguard.pyz" build --image-root "$BUILDROOT" --image-id "$IMAGE_VERSION"
mkdir -p "$BUILDROOT/usr/lib/systemd/system/sysinit.target.wants"
ln -s ../tuxphone-etcguard.service "$BUILDROOT/usr/lib/systemd/system/sysinit.target.wants/tuxphone-etcguard.service"
HOOK
