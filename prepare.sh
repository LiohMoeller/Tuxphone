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
pin=151051e208a9a488e008310164f1912cab713869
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
curl -fsSL --retry 3 https://www.debian.org/logos/openlogo-nd.svg -o ../debian.svg
echo '89a3ca1a1bc91610edcc637457e7275a159309f4621829b2a0170e28970cac20  ../debian.svg' | sha256sum -c -
python3 -c "import cairosvg; cairosvg.svg2png(url='../debian.svg',write_to='../logo.png',output_height=240,unsafe=True)"
convert ../logo.png -background black -gravity center -extent 360x360 -alpha remove -type TrueColor BMP3:splash/tuxphone.bmp
rm splash/bengalos-splash.bmp
cd mkosi.conf.d
# Keep systemd-boot's fallback entry reachable on a physical phone.
# BengalOS defaults to just one second, too short to select an older UKI.
# Preserve upstream boot counting and all other boot loader settings.
loader_conf=mkosi.extra/boot/loader/loader.conf
test -f "$loader_conf"
test "$(grep -Ec '^timeout [0-9]+
sed -i '/^        qcom\/sdm845-/d; /^Devicetrees=$/a\        qcom/sdm845-oneplus-enchilada.dtb' mkosi.profiles/device-sdm845/mkosi.conf
sed -i "s|^Devicetrees=.*|Devicetrees=qcom/sdm670-google-sargo.dtb|" mkosi.profiles/device-sdm670/mkosi.conf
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
# Configure the packaged SDSP daemon with the OnePlus sensor registry root.
mkdir -p "$device/mkosi.extra/usr/lib/systemd/system/hexagonrpcd.service.d" "$device/mkosi.extra/usr/lib/systemd/system/iio-sensor-proxy.service.d"
cat >"$device/mkosi.extra/usr/lib/systemd/system/hexagonrpcd.service.d/90-tuxphone.conf" <<'UNIT'
[Unit]
ConditionPathExists=/dev/fastrpc-sdsp
ConditionPathExists=/usr/share/qcom/sdm845/OnePlus/oneplus6/sensors/registry
[Service]
ExecStart=
ExecStart=/usr/bin/hexagonrpcd -f /dev/fastrpc-sdsp -s -R /usr/share/qcom/sdm845/OnePlus/oneplus6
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
test -x /usr/bin/hexagonrpcd || echo "WARNING: hexagonrpcd executable missing" >&2
test -f /usr/lib/systemd/system/hexagonrpcd.service || echo "WARNING: hexagonrpcd unit missing" >&2
 dpkg-query -W iio-sensor-proxy libssc2 hexagonrpcd || true
root=/usr/share/qcom/sdm845/OnePlus/oneplus6
for dir in "$root/sensors/registry" "$root/dsp/sdsp"; do
  if test -d "$dir"; then
    find "$dir" -type f | head -20
  else
    echo "WARNING: missing OnePlus sensor firmware directory: $dir" >&2
  fi
done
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
# Matrix from postmarketOS device-oneplus-enchilada (MR 4050).
cat >"$device/mkosi.extra/usr/lib/udev/rules.d/81-libssc-oneplus-enchilada.rules" <<'RULE'
SUBSYSTEM=="misc", KERNEL=="fastrpc-*", ENV{ACCEL_MOUNT_MATRIX}+="-1, 0, 0; 0, -1, 0; 0, 0, -1"
RULE

sed -i -e 's/ImageId=BengalOS/ImageId=Tuxphone/' -e '/^RootPassword=/d' -e 's/bengalos-splash/tuxphone/' -e '/^        bengalos-base$/a\        waydroid' mkosi.conf
sed -i -e 's/Phosh BengalOS roaming/Tuxphone Preview/' -e 's/Phosh BengalOS/Tuxphone/' -e 's/^ID=bengalos/ID=tuxphone/' -e 's|^HOME_URL=.*|HOME_URL="https://github.com/LiohMoeller/Tuxphone"|' -e 's|^\(SUPPORT_URL\|BUG_REPORT_URL\)=.*|\1="https://github.com/LiohMoeller/Tuxphone/issues"|' mkosi.postinst.d/004-os-release.sh.chroot
cat >mkosi.postinst.d/005-motd.sh.chroot <<'MOTD'
#!/bin/sh
set -eu
echo 'Tuxphone Preview' >/etc/motd
MOTD
sed -i 's/^Theme=phosh/Theme=spinner/' mkosi.extra/usr/share/plymouth/plymouthd.defaults mkosi.initrd.conf/mkosi.extra/etc/plymouth/plymouthd.conf
# Toolbx is optional for CLI development on the host. Keep Waydroid's LXC stack.
immutable=mkosi.profiles/image-immutable/mkosi.conf
grep -qx '        podman-toolbox' "$immutable"
sed -i '/^        podman-toolbox$/d' "$immutable"
# OnePlus 6 ABL can hang in fastboot on 25-character nested GPT labels.
# Keep the timestamp and both verity partitions with a short label prefix.
grep -Fq 'systemd.image_filter=usr=%i-%v:usr-verity=%i-%v-v:usr-verity-sig=%i-%v-vs:' "$immutable"
sed -i '/systemd\.image_filter=/s/=%i-%v/=tp-%v/g' "$immutable"
# Enforce one signed image policy: Qualcomm's inherited unprotected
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
# Keep the existing nested-GPT discovery rule while systemd issue 42667 remains
# unverified on real hardware. No firmware symlinks.
for tree in mkosi.extra mkosi.initrd.conf/mkosi.extra; do
  install -d "$tree/usr/lib/udev/rules.d"
  cat >"$tree/usr/lib/udev/rules.d/98-mark-subpartitions-workaround.rules" <<'RULE'
# Existing Android subpartition discovery compatibility (systemd issue 42667).
SUBSYSTEM=="block", ENV{ID_CDROM}!="1", ENV{ID_PART_GPT_AUTO_ROOT_DISK_NEEDS_LOOP}=="1", ENV{SYSTEMD_WANTS}+="systemd-loop@.service"
RULE
done
# Preserve the previous homed filesystem and zram settings as local configuration.
install -d mkosi.extra/usr/lib/systemd/homed.conf.d mkosi.extra/usr/lib/systemd/zram-generator.conf.d
printf '[Home]\nDefaultFileSystemType=ext4\n' >mkosi.extra/usr/lib/systemd/homed.conf.d/90-tuxphone.conf
printf '[zram0]\nzram-fraction = 2.0\nmax-zram-size = none\n' >mkosi.extra/usr/lib/systemd/zram-generator.conf.d/90-tuxphone.conf
fi
rm mkosi.sandbox/etc/apt/preferences.d/00-phosh-priority
cp -a mkosi.profiles/phosh mkosi.profiles/tuxphone
cd mkosi.profiles/tuxphone
cp "$mobile/profile" mkosi.conf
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
python3 audit-packages.py sid-index package-exceptions > packages.tsv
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
# Ship the verified remote descriptor so first-run registration is offline.
curl -fsSL --retry 3 https://dl.flathub.org/repo/flathub.flatpakrepo -o "$share/flathub.flatpakrepo"
echo "3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a  $share/flathub.flatpakrepo" | sha256sum -c -
install -m644 "$mobile/flathub.py" "$lib/tuxphone/"
install -m644 "$mobile/tuxphone-flathub.service" "$units/"
install -m644 "$mobile"/{test_regional.py,regional.py,keyboards.json,messages.json,account.py,palette.py,welcome.py,Welcome.qml,languages.json,greeter-powerdevilrc,patch_lockscreen.py,solar-system.jpg,greeter_components.py,CREDITS} "$lib/tuxphone/"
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
 "$loader_conf")" -eq 1
grep -qx 'timeout 1' "$loader_conf"
sed -i 's/^timeout 1$/timeout 5/' "$loader_conf"
grep -qx 'timeout 5' "$loader_conf"
# Include only the phone device trees selected for Tuxphone.
sed -i '/^        qcom\/sdm845-/d; /^Devicetrees=$/a\        qcom/sdm845-oneplus-enchilada.dtb' mkosi.profiles/device-sdm845/mkosi.conf
sed -i "s|^Devicetrees=.*|Devicetrees=qcom/sdm670-google-sargo.dtb|" mkosi.profiles/device-sdm670/mkosi.conf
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
# Configure the packaged SDSP daemon with the OnePlus sensor registry root.
mkdir -p "$device/mkosi.extra/usr/lib/systemd/system/hexagonrpcd.service.d" "$device/mkosi.extra/usr/lib/systemd/system/iio-sensor-proxy.service.d"
cat >"$device/mkosi.extra/usr/lib/systemd/system/hexagonrpcd.service.d/90-tuxphone.conf" <<'UNIT'
[Unit]
ConditionPathExists=/dev/fastrpc-sdsp
ConditionPathExists=/usr/share/qcom/sdm845/OnePlus/oneplus6/sensors/registry
[Service]
ExecStart=
ExecStart=/usr/bin/hexagonrpcd -f /dev/fastrpc-sdsp -s -R /usr/share/qcom/sdm845/OnePlus/oneplus6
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
test -x /usr/bin/hexagonrpcd || echo "WARNING: hexagonrpcd executable missing" >&2
test -f /usr/lib/systemd/system/hexagonrpcd.service || echo "WARNING: hexagonrpcd unit missing" >&2
 dpkg-query -W iio-sensor-proxy libssc2 hexagonrpcd || true
root=/usr/share/qcom/sdm845/OnePlus/oneplus6
for dir in "$root/sensors/registry" "$root/dsp/sdsp"; do
  if test -d "$dir"; then
    find "$dir" -type f | head -20
  else
    echo "WARNING: missing OnePlus sensor firmware directory: $dir" >&2
  fi
done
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
# Matrix from postmarketOS device-oneplus-enchilada (MR 4050).
cat >"$device/mkosi.extra/usr/lib/udev/rules.d/81-libssc-oneplus-enchilada.rules" <<'RULE'
SUBSYSTEM=="misc", KERNEL=="fastrpc-*", ENV{ACCEL_MOUNT_MATRIX}+="-1, 0, 0; 0, -1, 0; 0, 0, -1"
RULE

sed -i -e 's/ImageId=BengalOS/ImageId=Tuxphone/' -e '/^RootPassword=/d' -e 's/bengalos-splash/tuxphone/' -e '/^        bengalos-base$/a\        waydroid' mkosi.conf
sed -i -e 's/Phosh BengalOS roaming/Tuxphone Preview/' -e 's/Phosh BengalOS/Tuxphone/' -e 's/^ID=bengalos/ID=tuxphone/' -e 's|^HOME_URL=.*|HOME_URL="https://github.com/LiohMoeller/Tuxphone"|' -e 's|^\(SUPPORT_URL\|BUG_REPORT_URL\)=.*|\1="https://github.com/LiohMoeller/Tuxphone/issues"|' mkosi.postinst.d/004-os-release.sh.chroot
cat >mkosi.postinst.d/005-motd.sh.chroot <<'MOTD'
#!/bin/sh
set -eu
echo 'Tuxphone Preview' >/etc/motd
MOTD
sed -i 's/^Theme=phosh/Theme=spinner/' mkosi.extra/usr/share/plymouth/plymouthd.defaults mkosi.initrd.conf/mkosi.extra/etc/plymouth/plymouthd.conf
# Toolbx is optional for CLI development on the host. Keep Waydroid's LXC stack.
immutable=mkosi.profiles/image-immutable/mkosi.conf
grep -qx '        podman-toolbox' "$immutable"
sed -i '/^        podman-toolbox$/d' "$immutable"
# OnePlus 6 ABL can hang in fastboot on 25-character nested GPT labels.
# Keep the timestamp and both verity partitions with a short label prefix.
grep -Fq 'systemd.image_filter=usr=%i-%v:usr-verity=%i-%v-v:usr-verity-sig=%i-%v-vs:' "$immutable"
sed -i '/systemd\.image_filter=/s/=%i-%v/=tp-%v/g' "$immutable"
# Enforce one signed image policy: Qualcomm's inherited unprotected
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
# Keep the existing nested-GPT discovery rule while systemd issue 42667 remains
# unverified on real hardware. No firmware symlinks.
for tree in mkosi.extra mkosi.initrd.conf/mkosi.extra; do
  install -d "$tree/usr/lib/udev/rules.d"
  cat >"$tree/usr/lib/udev/rules.d/98-mark-subpartitions-workaround.rules" <<'RULE'
# Existing Android subpartition discovery compatibility (systemd issue 42667).
SUBSYSTEM=="block", ENV{ID_CDROM}!="1", ENV{ID_PART_GPT_AUTO_ROOT_DISK_NEEDS_LOOP}=="1", ENV{SYSTEMD_WANTS}+="systemd-loop@.service"
RULE
done
# Preserve the previous homed filesystem and zram settings as local configuration.
install -d mkosi.extra/usr/lib/systemd/homed.conf.d mkosi.extra/usr/lib/systemd/zram-generator.conf.d
printf '[Home]\nDefaultFileSystemType=ext4\n' >mkosi.extra/usr/lib/systemd/homed.conf.d/90-tuxphone.conf
printf '[zram0]\nzram-fraction = 2.0\nmax-zram-size = none\n' >mkosi.extra/usr/lib/systemd/zram-generator.conf.d/90-tuxphone.conf
fi
rm mkosi.sandbox/etc/apt/preferences.d/00-phosh-priority
cp -a mkosi.profiles/phosh mkosi.profiles/tuxphone
cd mkosi.profiles/tuxphone
cp "$mobile/profile" mkosi.conf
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
python3 audit-packages.py sid-index package-exceptions > packages.tsv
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
# Ship the verified remote descriptor so first-run registration is offline.
curl -fsSL --retry 3 https://dl.flathub.org/repo/flathub.flatpakrepo -o "$share/flathub.flatpakrepo"
echo "3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a  $share/flathub.flatpakrepo" | sha256sum -c -
install -m644 "$mobile/flathub.py" "$lib/tuxphone/"
install -m644 "$mobile/tuxphone-flathub.service" "$units/"
install -m644 "$mobile"/{test_regional.py,regional.py,keyboards.json,messages.json,account.py,palette.py,welcome.py,Welcome.qml,languages.json,greeter-powerdevilrc,patch_lockscreen.py,solar-system.jpg,greeter_components.py,CREDITS} "$lib/tuxphone/"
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
