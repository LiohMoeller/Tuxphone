#!/bin/bash
set -euo pipefail
profile=${1:?QA profile directory}
v=${2:?QA package version}
case "$v" in 1|2) ;; *) exit 2;; esac
[[ $(basename "$profile") == device-qemu ]]
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/DEBIAN" "$tmp/etc/tuxphone-etcguard-qa" "$profile/mkosi.extra/usr/lib/tuxphone" "$profile/mkosi.postinst.d"
printf 'Package: tuxphone-etcguard-qa\nVersion: %s\nArchitecture: all\nMaintainer: Tuxphone QA <qa@example.invalid>\nDescription: Disposable signed conffile qualification fixture\n' "$v" >"$tmp/DEBIAN/control"
for path in stock custom deleted; do
  printf 'version-%s-%s\n' "$v" "$path" >"$tmp/etc/tuxphone-etcguard-qa/$path"
  printf '/etc/tuxphone-etcguard-qa/%s\n' "$path" >>"$tmp/DEBIAN/conffiles"
done
if [[ $v == 2 ]]; then
  echo version-2-new >"$tmp/etc/tuxphone-etcguard-qa/new"
  echo /etc/tuxphone-etcguard-qa/new >>"$tmp/DEBIAN/conffiles"
fi
dpkg-deb --root-owner-group --build "$tmp" "$profile/mkosi.extra/usr/lib/tuxphone/etcguard-qa.deb"
cat >"$profile/mkosi.postinst.d/098-etcguard-qa.chroot" <<'HOOK'
#!/bin/sh
set -eu
dpkg --force-confnew -i /usr/lib/tuxphone/etcguard-qa.deb
test "$(dpkg-query -W -f='${Version}' tuxphone-etcguard-qa)" = "@QA_VERSION@"
printf '%s\n' '@QA_VERSION@' > /usr/lib/tuxphone/etcguard-qa-version
rm /usr/lib/tuxphone/etcguard-qa.deb
HOOK
sed -i "s/@QA_VERSION@/$v/g" "$profile/mkosi.postinst.d/098-etcguard-qa.chroot"
chmod 755 "$profile/mkosi.postinst.d/098-etcguard-qa.chroot"
