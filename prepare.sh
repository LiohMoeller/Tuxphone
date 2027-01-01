#!/bin/bash
set -Eeuo pipefail
trap 'rc=$?; echo "prepare.sh: failed at line ${LINENO}: ${BASH_COMMAND} (exit ${rc})" >&2' ERR
set -x
cd "$(dirname "$0")"
project=$PWD
# Build 267's hardware-validated SDM845 policy is also used for QEMU.
# Other phone targets retain their existing recipe and package exceptions,
# but all Qualcomm phones explicitly prefer the BengalOS hardware stack.
target=${1:-qemu}
case "$target" in
  sdm845|qemu) control=true ;;
  sdm670|sc7280) control=false ;;
  *) echo "Unknown preparation target: $target" >&2; exit 2 ;;
esac
pin=f24cc3297f19ce405df13bddaa7b7bca3d3c0137
mkdir -p work
recipes=${RECIPES:-https://github.com/LiohMoeller/bengalos-recipes.git}
# Use our GitHub mirror so builds do not depend on Salsa availability.
# Retry clone failures; never continue with a partial
# checkout or a different revision.
for attempt in 1 2 3 4 5; do
  rm -rf work/base
  if git -c http.version=HTTP/1.1 clone --no-checkout "$recipes" work/base; then
    break
  fi
  rm -rf work/base
  if (( attempt == 5 )); then
    echo "Unable to clone BengalOS recipes after $attempt attempts: $recipes" >&2
    exit 1
  fi
  delay=$((attempt * 10))
  echo "Recipe server clone failed; retrying in ${delay}s (attempt $((attempt + 1))/5)." >&2
  sleep "$delay"
done
cd work/base
git checkout --detach "$pin"
while IFS=$'\t' read -r soc id name; do
  test -f "mkosi.conf.d/mkosi.profiles/device-$soc/mkosi.conf"
  grep -Fq "($id)" "docs/devices/$soc.md"
done < ../../devices.tsv
curl -fsSL --retry 3 --retry-all-errors --connect-timeout 15 --max-time 60 --retry-max-time 180 https://www.debian.org/logos/openlogo-nd.svg -o ../debian.svg
echo '89a3ca1a1bc91610edcc637457e7275a159309f4621829b2a0170e28970cac20  ../debian.svg' | sha256sum -c -
python3 -c "import cairosvg; cairosvg.svg2png(url='../debian.svg',write_to='../logo.png',output_height=240,unsafe=True)"
convert ../logo.png -background black -gravity center -extent 360x360 -alpha remove -type TrueColor BMP3:splash/tuxphone.bmp
rm splash/bengalos-splash.bmp
cd mkosi.conf.d
# Keep upstream systemd-boot entries usable for manual rollback on a phone.
# Match the pinned BengalOS loader template exactly; fail closed if it changes.
loader_conf=mkosi.extra/boot/loader/loader.conf
test -f "$loader_conf"
grep -qx 'timeout 1' "$loader_conf"
sed -i 's/^timeout 1$/timeout 5/' "$loader_conf"
grep -qx 'timeout 5' "$loader_conf"
# Include only the phone device trees selected for Tuxphone.
sed -i '/^        qcom\/sdm845-/d; /^Devicetrees=$/a\        qcom/sdm845-oneplus-enchilada.dtb' mkosi.profiles/device-sdm845/mkosi.conf
sed -i "s|^Devicetrees=.*|Devicetrees=qcom/sdm670-google-sargo.dtb|" mkosi.profiles/device-sdm670/mkosi.conf
# Add data-only camera tuning after package installation, on the applicable phones only.
python3 "$project/mobile/softisp.py" stage "$target" "mkosi.profiles/device-$target"
# Only Sargo uses secure ADSP and the associated suspend workaround.
if [[ "$target" == sdm670 ]]; then
  sh "$project/mobile/sargo-sensors/install.sh" mkosi.profiles/device-sdm670
fi
# All supported Tuxphone targets in this build matrix are Qualcomm SoCs
# (SDM845, SDM670 and SC7280). Enable the Qualcomm UART kernel console
# consistently across them. It is silent on the normal display; it provides
# early-boot diagnostics and may work around timing-sensitive startup issues.
device=mkosi.profiles/device-qcom
mkdir -p "$device/mkosi.conf.d"
cat >"$device/mkosi.conf.d/89-tuxphone-uart-console.conf" <<'UART'
[Content]
KernelCommandLine=console=ttyMSM0,115200
UART
# OnePlus 6: Qualcomm sensor DSP support, isolated from QEMU and other SoCs.
device=mkosi.profiles/device-sdm845
mkdir -p "$device/mkosi.conf.d" "$device/mkosi.extra/usr/lib/udev/rules.d"
cat >"$device/mkosi.conf.d/90-tuxphone-sensors.conf" <<'SENSORS'
[Content]
Packages=hexagonrpcd
SENSORS
# Use Debian's packaged board-aware /usr/bin/hexagonrpcd wrapper.
# It selects fastrpc-sdsp, -d sdsp and Droid Juicer's persistent root on SDM845.
# Sensor files are extracted from this phone, not bundled in the immutable image.
# Do not override ExecStart or the packaged unprivileged service sandbox.
mkdir -p "$device/mkosi.extra/usr/lib/systemd/system/hexagonrpcd.service.d" "$device/mkosi.extra/usr/lib/systemd/system/iio-sensor-proxy.service.d"
cat >"$device/mkosi.extra/usr/lib/systemd/system/hexagonrpcd.service.d/90-tuxphone.conf" <<'UNIT'
[Unit]
After=droid-juicer.service
RequiresMountsFor=/var/lib/droid-juicer/sensors
ConditionPathExists=/dev/fastrpc-sdsp
ConditionPathIsDirectory=/var/lib/droid-juicer/sensors/sensors/registry
ConditionPathIsDirectory=/var/lib/droid-juicer/sensors/dsp/sdsp
[Service]
Restart=on-failure
RestartSec=3s
UNIT
# iio-sensor-proxy.service pulls in hexagonrpcd via Wants= and After= below.
# Do not add a dangling symlink in mkosi.extra: mkosi dereferences it while copying profiles.
cat >"$device/mkosi.extra/usr/lib/systemd/system/iio-sensor-proxy.service.d/90-tuxphone.conf" <<'UNIT'
[Unit]
Wants=hexagonrpcd.service
After=hexagonrpcd.service
UNIT
mkdir -p "$device/mkosi.postinst.d"
cat >"$device/mkosi.postinst.d/096-tuxphone-sensors.chroot" <<'CHECK'
#!/bin/sh
set -eu
test -x /usr/bin/hexagonrpcd
test -f /usr/lib/systemd/system/hexagonrpcd.service
dpkg-query -W iio-sensor-proxy libssc2 hexagonrpcd
# Verify the actual packaged contract; the proprietary sensor files are
# extracted into /var from the phone only on first boot, not in this chroot.
grep -Fx 'ExecStart=/usr/bin/hexagonrpcd' /usr/lib/systemd/system/hexagonrpcd.service
grep -Fq '/dev/fastrpc-sdsp' /usr/bin/hexagonrpcd
grep -Fq 'hexagonrpcd_dsp=${hexagonrpcd_dsp:-"sdsp"}' /usr/bin/hexagonrpcd
grep -Fq '/var/lib/droid-juicer/sensors/' /usr/bin/hexagonrpcd
config=/usr/share/droid-juicer/configs/oneplus,enchilada.toml
grep -Fq 'destination = "/var/lib/droid-juicer/sensors/dsp"' "$config"
grep -Fq '{ name = "sdsp" }' "$config"
grep -Fq 'destination = "/var/lib/droid-juicer/sensors/sensors"' "$config"
grep -Fq '{ name = "sensors/registry/registry" }' "$config"
grep -aq 'ssc-accel' /usr/libexec/iio-sensor-proxy
grep -Fq 'ENV{IIO_SENSOR_PROXY_TYPE}+="ssc-accel"' /usr/lib/udev/rules.d/81-libssc-oneplus-enchilada.rules
echo 'OnePlus 6: Debian board wrapper, persistent Droid Juicer sensor paths and opt-in SSC accelerometer verified; device test required.'
CHECK
chmod 755 "$device/mkosi.postinst.d/096-tuxphone-sensors.chroot"
if [[ "$control" == true ]]; then
# Fail closed if the phone-specific exceptions or canonical GPU blob are missing.
cat >"$device/mkosi.postinst.d/097-tuxphone-firmware.chroot" <<'CHECK'
#!/bin/sh
set -eu
version=$(dpkg-query -W -f='${Version}' droid-juicer)
case "$version" in *bengalos*) ;; *) echo "Wrong droid-juicer version: $version" >&2; exit 1;; esac
dpkg-query -W -f='${db:Status-Status}\n' bengalos-firmware-qcom | grep -Fx installed
test -s /usr/lib/firmware/qcom/sdm845/OnePlus/enchilada/a630_zap.mbn
grep -Fq 'destination = "qcom/sdm845/OnePlus/enchilada"' /usr/share/droid-juicer/configs/oneplus,enchilada.toml
dpkg-query -W -f='${db:Status-Status}\n' bengalos-kernel-sdm845 | grep -Fx installed
echo "SDM845: BengalOS kernel, extraction config and early GPU firmware verified"
CHECK
chmod 755 "$device/mkosi.postinst.d/097-tuxphone-firmware.chroot"
fi
# Keep the other Qualcomm recipes intact, but require the same firmware origin.
if [[ "$control" == false ]]; then
  qcom=mkosi.profiles/device-qcom/mkosi.conf
  # Explicitly request the extractor, independently of metapackage dependencies.
  grep -qx '        bengalos-hw-support-qcom' "$qcom"
  sed -i '/^        bengalos-hw-support-qcom$/a\        droid-juicer' "$qcom"
  device_other="mkosi.profiles/device-$target"
  mkdir -p "$device_other/mkosi.postinst.d"
  hook="$device_other/mkosi.postinst.d/097-tuxphone-firmware.chroot"
  printf '#!/bin/sh\nset -eu\nexpected_kernel=%s\n' "bengalos-kernel-$target" >"$hook"
  cat >>"$hook" <<'CHECK'
dpkg-query -W -f='${db:Status-Status}\n' "$expected_kernel" | grep -Fx installed
dpkg-query -W -f='${db:Status-Status}\n' bengalos-firmware-qcom | grep -Fx installed
version=$(dpkg-query -W -f='${Version}' droid-juicer)
case "$version" in *bengalos*) ;; *) echo "Wrong droid-juicer version: $version" >&2; exit 1;; esac
dpkg-query -W -f='${db:Status-Status}\n' droid-juicer | grep -Fx installed
echo "$expected_kernel: BengalOS kernel, firmware and droid-juicer verified ($version)"
CHECK
  chmod 755 "$hook"
fi
# This SDM845 profile contains only OnePlus 6. Keep the known Nura/
# postmarketOS mount matrix (MR 4050), but apply it to its actual sensor DSP.
# iio-sensor-proxy 3.9 ships SSC accel disabled by default; activate only
# the known OnePlus 6 sensor path. Do not opt into proximity or other DSPs.
# Let udev request the daemon if the device appears after the early boot job.
cat >"$device/mkosi.extra/usr/lib/udev/rules.d/81-libssc-oneplus-enchilada.rules" <<'RULE'
ACTION!="remove", SUBSYSTEM=="misc", KERNEL=="fastrpc-sdsp", ENV{ACCEL_MOUNT_MATRIX}="-1, 0, 0; 0, -1, 0; 0, 0, -1", ENV{IIO_SENSOR_PROXY_TYPE}+="ssc-accel", TAG+="systemd", ENV{SYSTEMD_WANTS}+="hexagonrpcd.service"
RULE

sed -i -e 's/ImageId=BengalOS/ImageId=Tuxphone/' -e '/^RootPassword=/d' -e 's/bengalos-splash/tuxphone/' -e '/^        bengalos-base$/a\        waydroid' mkosi.conf
sed -i -e 's/Phosh BengalOS roaming/Tuxphone Preview/' -e 's/Phosh BengalOS/Tuxphone/' -e 's/^ID=bengalos/ID=tuxphone/' -e 's|^HOME_URL=.*|HOME_URL="https://github.com/LiohMoeller/Tuxphone"|' -e 's|^\(SUPPORT_URL\|BUG_REPORT_URL\)=.*|\1="https://github.com/LiohMoeller/Tuxphone/issues"|' mkosi.postinst.d/004-os-release.sh.chroot
cat >mkosi.postinst.d/005-motd.sh.chroot <<'MOTD'
#!/bin/sh
set -eu
echo 'Tuxphone Preview' >/etc/motd
MOTD
# Upstream changed the initrd theme from phosh to bengalos. Debian Sid
# provides neither custom theme; retain Tuxphone's intended packaged spinner.
python3 "$project/ci/normalize_plymouth.py" \
  mkosi.extra/usr/share/plymouth/plymouthd.defaults \
  mkosi.initrd.conf/mkosi.extra/etc/plymouth/plymouthd.conf
# Toolbx is optional for CLI development on the host. Keep Waydroid's LXC stack.
immutable=mkosi.profiles/image-immutable/mkosi.conf
grep -qx '        podman-toolbox' "$immutable"
sed -i '/^        podman-toolbox$/d' "$immutable"
# OnePlus 6 ABL can hang in fastboot on 25-character nested GPT labels.
# Keep the timestamp and both verity partitions with a short label prefix.
grep -Fq 'systemd.image_filter=usr=%i-%v:usr-verity=%i-%v-v:usr-verity-sig=%i-%v-vs:' "$immutable"
sed -i '/systemd\.image_filter=/s/=%i-%v/=tp-%v/g' "$immutable"
# Preserve upstream OTA slot discovery and enforce one signed image policy: Qualcomm's inherited unprotected
# override must not supersede the immutable profile's usr=signed policy.
qcom_conf=mkosi.profiles/device-qcom/mkosi.conf
python3 "$project/ci/normalize_kernel_policy.py" "$qcom_conf" "$immutable"
for dir in mkosi.repart mkosi.extra/usr/lib/repart.d; do
  sed -i 's/^Label=%M-%A/Label=tp-%A/' \
    "mkosi.profiles/image-immutable/$dir/"{10-usr-verity-sig,11-usr-verity,12-usr}.conf
done
# Allocate identical 6 GiB A/B system slots on every supported device.
for slot in 12-usr 22-usr; do
  conf="mkosi.profiles/image-immutable/mkosi.extra/usr/lib/repart.d/$slot.conf"
  grep -qx 'SizeMinBytes=5G' "$conf"
  grep -qx 'SizeMaxBytes=5G' "$conf"
  sed -i -e 's/^SizeMinBytes=5G$/SizeMinBytes=6G/' -e 's/^SizeMaxBytes=5G$/SizeMaxBytes=6G/' "$conf"
done
# Build the signed conffile manifest after the pinned immutable factory snapshot.
sh "$project/mobile/etcguard/stage.sh" mkosi.profiles/image-immutable
# Preview builds have disposable keys. Do not follow upstream system updates.
rm mkosi.profiles/image-immutable/mkosi.extra/usr/lib/sysupdate.d/*.{feature,transfer}
rm mkosi.extra/usr/lib/systemd/import-pubring.pgp
# Main image includes Waydroid directly. Skip upstream optional sysext overlays.
mv mkosi.images ../../unused-images
grep -qx '        waydroid' mkosi.conf
grep -qx 'ImageId=Tuxphone' mkosi.conf
test -s ../splash/tuxphone.bmp
# Sid for the target. Keep the known mkosi toolchain.
sed -i 's/^Release=forky$/Release=sid/' mkosi.conf
sed -i 's/^VERSION_CODENAME=roaming/VERSION_CODENAME=sid/' mkosi.postinst.d/004-os-release.sh.chroot
mobile=$project/mobile
echo "45fb299eed093c5eeb232e723221bc72fd5db989ac01a49274279b6d74332d0c  $mobile/solar-system.jpg" | sha256sum -c -
for tree in mkosi.extra mkosi.initrd.conf/mkosi.extra; do
  python3 "$mobile/spinner.py" "$tree/usr/share/plymouth/themes/spinner"
done
# Verify the actual final initramfs tree, not merely the recipe template.
# The generated PNG hashes must survive package installation and extra-tree merge.
hook=mkosi.initrd.conf/mkosi.postinst.d/999-tuxphone-spinner.chroot
mkdir -p "$(dirname "$hook")"
test ! -e "$hook"
{
  cat <<'CHECK'
#!/bin/sh
set -eu
conf=/etc/plymouth/plymouthd.conf
test "$(grep -c '^Theme=' "$conf")" = 1
grep -Fxq 'Theme=spinner' "$conf"
grep -Fxq 'ModuleName=two-step' /usr/share/plymouth/themes/spinner/spinner.plymouth
cd /
sha256sum --strict -c - <<'SUMS'
CHECK
  ( cd mkosi.initrd.conf/mkosi.extra
    sha256sum usr/share/plymouth/themes/spinner/{throbber,animation}-*.png
  )
  printf '%s\n' SUMS "echo 'Tuxphone initrd: spinner theme and custom frames verified'"
} >"$hook"
chmod 755 "$hook"
if [[ "$control" == true ]]; then
# Build 267 control policy: audited Debian userspace and BengalOS SDM845 kernel.
# Retain the existing disk/boot recipe; replace the audited metapackage dependencies.
python3 - <<'PYTHON'
from pathlib import Path
def replace(path, old, new):
    p = Path(path)
    s = p.read_text()
    assert old in s, (path, old)
    p.write_text(s.replace(old, new))
replace("mkosi.conf", "        bengalos-base\n", """        btrfs-progs
        busybox
        ca-certificates
        dosfstools
        e2fsprogs
        file
        hwdata
        inetutils-ping
        iptables
        iw
        kbd
        kitty-terminfo
        less
        locales
        login
        mmc-utils
        mount
        nano
        neard
        network-manager
        openssh-client
        openssh-server
        openssl
        passwd
        pulseaudio-utils
        rfkill
        rtkit
        screen
        systemd
        systemd-boot
        systemd-resolved
        systemd-tpm
        systemd-zram-generator
        usb-modeswitch
        usbutils
        wireless-regdb
        wireless-tools
        wpasupplicant
""")
replace("mkosi.conf", "        bengalos-initramfs\n", "        mount\n        plymouth-themes\n        systemd-tpm\n")
p = "mkosi.profiles/device-qcom/mkosi.conf"
replace(p, "        bengalos-firmware-qcom\n        bengalos-hw-support-qcom\n", """        81voltd
        alsa-ucm-conf
        droid-juicer
        bengalos-firmware-qcom
        firmware-atheros
        firmware-qcom-soc
        hexagonrpcd
        libdrm-freedreno1
        libqmi-utils
        make-dynpart-mappings
        protection-domain-mapper
        qcom-phone-utils
        qrtr-tools
        rmtfs
        tqftpserv
        systemd-container
""")
replace(p, "        bengalos-firmware-qcom\n        bengalos-hw-support-qcom-initramfs\n", "        bengalos-firmware-qcom\n        systemd-container\n")
PYTHON
# Debian systemd 263-1 includes upstream nested-GPT partition discovery.
# Verify the actual target /usr and UKI initrd rules in the final image audit;
# do not ship the broader historical compatibility rule in either tree.
# Preserve the previous zram settings as local configuration.
install -d mkosi.extra/usr/lib/systemd/zram-generator.conf.d
printf '[zram0]\nzram-fraction = 2.0\nmax-zram-size = none\n' >mkosi.extra/usr/lib/systemd/zram-generator.conf.d/90-tuxphone.conf
fi
# Both root and initrd can inherit the obsolete rule from the retained
# Qualcomm initramfs support package. Retire that exact file at build time.
for hooks in mkosi.postinst.d mkosi.initrd.conf/mkosi.postinst.d; do
  install -Dm755 "$mobile/retire-nested-gpt.chroot" "$hooks/099-tuxphone-nested-gpt.chroot"
done
rm mkosi.sandbox/etc/apt/preferences.d/00-phosh-priority
cp -a mkosi.profiles/phosh mkosi.profiles/tuxphone
cd mkosi.profiles/tuxphone
cp "$mobile/profile" mkosi.conf
# Use the target Sid build overlay, not the host's KDE libraries.
# Source paths are explicit; only compiled outputs enter the immutable image.
printf '\n[Build]\nBuildSources=%s:tuxphone-profile-kcm %s:tuxphone-backup-kcm\n' "$mobile/profile-kcm" "$mobile/backup-kcm" >>mkosi.conf
mkdir -p mkosi.build.d
install -m755 "$mobile/profile-kcm/build.chroot" mkosi.build.d/095-profile-kcm.chroot
install -m755 "$mobile/backup-kcm/build.chroot" mkosi.build.d/096-backup-kcm.chroot
rm mkosi.sandbox/etc/apt/sources.list.d/experimental.list
# Authenticate the original archive; only explicitly allowed hardware/recipe packages may come from it.
mv mkosi.pkgmngr/etc/apt/sources.list.d/phosh-nightly.sources mkosi.sandbox/etc/apt/sources.list.d/
rmdir -p mkosi.pkgmngr/etc/apt/sources.list.d
prefs=mkosi.sandbox/etc/apt/preferences.d
mkdir -p "$prefs"
if [[ "$control" == true ]]; then
cat >"$prefs/tuxphone" <<'PREFS'
Package: droid-juicer bengalos-firmware-qcom bengalos-kernel-sdm845 linux-image-*-sdm845+
Pin: origin "deb.phosh.mobi"
Pin-Priority: 991

Package: *
Pin: origin "deb.phosh.mobi"
Pin-Priority: -1
PREFS
  policy="$mobile/package-exceptions-sdm845"
else
{
  # Prefer the same archive for the three hardware components on every phone.
  printf 'Package: droid-juicer bengalos-firmware-qcom bengalos-kernel-%s linux-image-*-%s+\nPin: origin "deb.phosh.mobi"\nPin-Priority: 991\n\n' "$target" "$target"
  while IFS='|' read -r packages rest; do
    [[ -n "$packages" && "$packages" != '#'* && "$packages" != tuxupdate ]] || continue
    read -r -a package_names <<< "$packages"
    for pkg in "${package_names[@]}"; do
      case "$pkg" in
        droid-juicer|bengalos-firmware-qcom|"bengalos-kernel-$target"|"linux-image-*-$target+") continue ;;
      esac
      printf 'Package: %s\nPin: origin "deb.phosh.mobi"\nPin-Priority: 100\n\n' "$pkg"
    done
  done < "$mobile/package-exceptions"
  printf 'Package: *\nPin: origin "deb.phosh.mobi"\nPin-Priority: -1\n'
} > "$prefs/tuxphone"
  policy="$mobile/package-exceptions"
fi
mkdir -p mkosi.extra/usr
cp -a "$project/work/sid/usr/." mkosi.extra/usr/
install -Dm644 "$project/work/sid/version" mkosi.extra/usr/lib/tuxphone/sid-version
install -Dm644 "$project/work/sid/index" mkosi.extra/usr/lib/tuxphone/sid-index
install -Dm644 "$project/ci/audit-packages.py" mkosi.extra/usr/lib/tuxphone/audit-packages.py
install -Dm644 "$policy" mkosi.extra/usr/lib/tuxphone/package-exceptions
mkdir -p mkosi.postinst.d
# Host postinst sees the authenticated package-manager metadata used by mkosi.
# A chroot postinst cannot access those lists; refresh the audit before 096.
install -Dm755 "$project/ci/capture-sid-index.py" mkosi.postinst.d/094-capture-sid-index
install -Dm755 "$mobile/install.chroot" mkosi.postinst.d/095-session.chroot
# Install the separately version-pinned native update client in every device image.
cat >mkosi.postinst.d/096-tuxupdate.chroot <<'UPDATE'
#!/bin/sh
set -eu
deb=/usr/lib/tuxphone/tuxupdate.deb
version=$(sed -n 's/^version=//p' /usr/lib/tuxphone/update-app.lock)
arch=$(dpkg --print-architecture)
test -s "$deb" || { echo "Missing staged update package: $deb" >&2; exit 1; }
dpkg -i "$deb"
rm -f "$deb"
if test -s /usr/lib/tuxupdate/feed; then
    test -f /usr/lib/tuxupdate/provider.py
    systemd-analyze verify --man=no tuxupdate-provider.socket tuxupdate-provider@check.service
    mkdir -p /usr/lib/systemd/system/sockets.target.wants
    ln -sfn ../tuxupdate-provider.socket /usr/lib/systemd/system/sockets.target.wants/tuxupdate-provider.socket
fi
test -s /usr/share/icons/hicolor/scalable/apps/ch.spacefun.tuxupdate.svg
test -x /usr/bin/tuxupdate
dpkg-query -W -f='${Status} ${Version} ${Architecture}' tuxupdate | grep -Fx "install ok installed $version $arch"
test -s /usr/share/applications/ch.spacefun.tuxupdate.desktop
test -s /usr/share/metainfo/ch.spacefun.tuxupdate.metainfo.xml
test -L /usr/lib/systemd/user/timers.target.wants/tuxupdate-check.timer
systemd-analyze verify /usr/lib/systemd/user/tuxupdate-check.service /usr/lib/systemd/user/tuxupdate-check.timer
cd /usr/lib/tuxphone
test "$(dpkg-query -W -f='${Version}' systemd)" = "$(cat sid-version)"
if test -f etcguard-qa-version; then
    qa_version=$(cat etcguard-qa-version)
    case "$qa_version" in 1|2) ;; *) echo "Invalid QA marker" >&2; exit 1;; esac
    python3 audit-packages.py sid-index package-exceptions "--etcguard-qa=$qa_version" > packages.tsv
    rm etcguard-qa-version
else
    python3 audit-packages.py sid-index package-exceptions > packages.tsv
fi
awk '$NF == "exception" || $4 == "systemd"' packages.tsv
rm sid-index audit-packages.py
UPDATE
if [[ "$control" == true ]]; then
cat >>mkosi.postinst.d/096-tuxupdate.chroot <<'KERNELCHECK'
# The phone hook requires BengalOS; the QEMU image still requires the official ARM64 kernel.
if dpkg-query -W -f='${db:Status-Status}\n' bengalos-kernel-sdm845 2>/dev/null | grep -Fxq installed; then
    echo "SDM845 kernel exception present"
else
    dpkg-query -W -f='${db:Status-Status}\n' linux-image-arm64 | grep -Fx installed
fi
KERNELCHECK
fi
chmod 755 mkosi.postinst.d/096-tuxupdate.chroot
share=mkosi.extra/usr/share/tuxphone
lib=mkosi.extra/usr/lib
units=$lib/systemd/user
mkdir -p "$share" "$units/graphical-session.target.wants" "$lib/tuxphone" "$lib/systemd/system"
# The inner filesystem default belongs to every phone profile. Existing
# homed identities explicitly retain their recorded filesystem and policy.
install -d "$lib/systemd/homed.conf.d"
printf '[Home]\nDefaultFileSystemType=btrfs\n' >"$lib/systemd/homed.conf.d/90-tuxphone.conf"
# Ship the verified remote descriptor so first-run registration is offline.
curl -fsSL --retry 3 https://dl.flathub.org/repo/flathub.flatpakrepo -o "$share/flathub.flatpakrepo"
echo "3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a  $share/flathub.flatpakrepo" | sha256sum -c -
install -m644 "$mobile/flathub.py" "$lib/tuxphone/"
install -m644 "$mobile/settings_launchers.py" "$lib/tuxphone/"
install -m644 "$mobile/backupctl.py" "$lib/tuxphone/"
install -Dm644 "$project/website/icon.png" mkosi.extra/usr/share/icons/hicolor/128x128/apps/tuxphone.png
install -m644 "$mobile"/tuxphone-backup*.service "$mobile"/tuxphone-backup-*.timer "$units/"
install -Dm644 "$mobile/profile-kcm/homed-profile.rules" "mkosi.extra/usr/share/polkit-1/rules.d/30-tuxphone-profile.rules"
install -Dm644 "$mobile/profile-kcm/settings-policy.conf" "$lib/tuxphone/settings-policy/kdeglobals"
install -m644 "$mobile/tuxphone-flathub.service" "$units/"
# Donation policy and service are immutable /usr assets, not a writable /etc
# default that would only take effect on a fresh install.
install -Dm755 "$mobile/donation.py" "$lib/tuxphone/donation.py"
install -Dm644 "$mobile/donation-kded5rc" "$lib/tuxphone/settings-policy/kded5rc"
install -Dm644 "$mobile/ch.spacefun.tuxphone-donation.desktop" mkosi.extra/usr/share/applications/ch.spacefun.tuxphone-donation.desktop
install -m644 "$mobile"/tuxphone-donation.{service,timer} "$units/"
install -Dm644 "$mobile/tuxphone-donation-session.conf" "$units/graphical-session.target.d/90-tuxphone-donation.conf"
install -m644 "$mobile"/{test_regional.py,regional.py,keyboards.json,messages.json,account.py,avatars.py,palette.py,welcome.py,Welcome.qml,languages.json,greeter-powerdevilrc,patch_lockscreen.py,solar-system.jpg,greeter_components.py,CREDITS} "$lib/tuxphone/"
install -m755 "$mobile/greeter" "$mobile/run-welcome" "$mobile/wizard" "$mobile/session" "$lib/tuxphone/"
# KDE 6.8 ships an empty Japanese initial-start catalogue. Keep our
# translation in the wizard's private XDG_DATA_DIRS, outside package files.
wizard_ja="$lib/tuxphone/wizard-data/locale/ja/LC_MESSAGES"
mkdir -p "$wizard_ja"
msgfmt --check -o "$wizard_ja/plasma_org.kde.plasma.mobileinitialstart.mo" "$mobile/wizard-ja.po"
# The Folio app drawer needs its own domain in the Plasma session.
folio_ja="$lib/tuxphone/desktop-data/locale/ja/LC_MESSAGES"
mkdir -p "$folio_ja"
msgfmt --check -o "$folio_ja/plasma_applet_org.kde.plasma.mobile.homescreen.folio.mo" "$mobile/folio-ja.po"
convert "$mobile/solar-system.jpg" "$lib/tuxphone/space.png"
# Rasterise the branded screen with its photo embedded. Qt SVG cannot
# reliably resolve an external image in the screen locker.
python3 - "$mobile" "$lib/tuxphone/lockscreen.png" <<'PYTHON'
import base64, cairosvg, sys
from pathlib import Path
assets = Path(sys.argv[1])
svg = (assets / "lockscreen.svg").read_bytes()
photo = b"data:image/jpeg;base64," + base64.b64encode((assets / "solar-system.jpg").read_bytes())
source = b"file:///usr/lib/tuxphone/solar-system.jpg"
assert svg.count(source) == 1
cairosvg.svg2png(bytestring=svg.replace(source, photo), write_to=sys.argv[2])
PYTHON
install -m644 "$mobile"/tuxphone-account* "$mobile"/tuxphone-locale* "$lib/systemd/system/"
install -Dm644 -t "$lib/systemd/user" "$mobile"/tuxphone-sync.* "$mobile"/tuxphone-logout.service
install -Dm644 "$mobile/greetd.toml" "$lib/tuxphone/greetd.toml"
install -Dm644 "$mobile/10-tuxphone.conf" "$lib/systemd/system/greetd.service.d/10-tuxphone.conf"
install -Dm644 "$mobile/kwinrc" mkosi.extra/etc/xdg/kwinrc
install -Dm644 "$mobile/flatpak.rules" mkosi.extra/usr/share/polkit-1/rules.d/00-tuxphone-flatpak.rules
install -Dm644 "$mobile/timezone.rules" mkosi.extra/usr/share/polkit-1/rules.d/10-tuxphone-timezone.rules
install -Dm644 "$mobile/update.rules" mkosi.extra/usr/share/polkit-1/rules.d/20-tuxphone-update.rules
install -Dm755 "$mobile/update_authorization.py" "$lib/tuxphone/update_authorization.py"
install -Dm755 "$mobile/ota_sleep_guard.py" "$lib/tuxphone/ota_sleep_guard.py"
install -Dm644 "$mobile/tuxphone-ota-sleep-guard.service" "$lib/systemd/system/tuxphone-ota-sleep-guard.service"
install -Dm644 "$mobile/sysupdated-sleep-guard.conf" "$lib/systemd/system/systemd-sysupdated.service.d/20-tuxphone-sleep-guard.conf"
cat >mkosi.extra/etc/xdg/kscreenlockerrc <<'LOCK'
[Greeter]
WallpaperPlugin=org.kde.image

[Greeter][Wallpaper][org.kde.image][General]
Image=file:///usr/lib/tuxphone/lockscreen.png
PreviewImage=file:///usr/lib/tuxphone/lockscreen.png
LOCK
if [[ "$control" == true ]]; then
# Keep boot diagnostics across reboots, including a forced reboot after first boot.
install -d "$lib/systemd/journald.conf.d"
cat >"$lib/systemd/journald.conf.d/90-tuxphone-persistent.conf" <<'JOURNAL'
[Journal]
Storage=persistent
SystemMaxUse=100M
RuntimeMaxUse=20M
SyncIntervalSec=15s
JOURNAL
fi
mkdir -p "$lib/systemd/system-preset"
printf 'enable greetd.service\nenable systemd-homed.service\ndisable ssh.service\ndisable ssh.socket\n' > "$lib/systemd/system-preset/01-tuxphone.preset"
