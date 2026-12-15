#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
project=$PWD
pin=98c9f9480a964c3e04e8d311a8a1222966c9ad61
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
for dir in mkosi.repart mkosi.extra/usr/lib/repart.d; do
  sed -i 's/^Label=%M-%A/Label=tp-%A/' \
    "mkosi.profiles/image-immutable/$dir/"{10-usr-verity-sig,11-usr-verity,12-usr}.conf
done
# Preview builds have disposable keys. Do not follow upstream system updates.
rm mkosi.profiles/image-immutable/mkosi.extra/usr/lib/sysupdate.d/*.{feature,transfer}
rm mkosi.extra/usr/lib/systemd/import-pubring.pgp
# Main image includes Waydroid directly. Skip upstream optional sysext overlays.
mv mkosi.images ../../unused-images
grep -qx '        waydroid' mkosi.conf
grep -qx 'ImageId=Tuxphone' mkosi.conf
test -s ../splash/tuxphone.bmp
# Sid for the target. Keep the known mkosi toolchain and the hardware archive.
sed -i 's/^Release=forky$/Release=sid/' mkosi.conf
sed -i 's/^VERSION_CODENAME=roaming/VERSION_CODENAME=sid/' mkosi.postinst.d/004-os-release.sh.chroot
mobile=$project/mobile
echo "45fb299eed093c5eeb232e723221bc72fd5db989ac01a49274279b6d74332d0c  $mobile/solar-system.jpg" | sha256sum -c -
for tree in mkosi.extra mkosi.initrd.conf/mkosi.extra; do
  python3 "$mobile/spinner.py" "$tree/usr/share/plymouth/themes/spinner"
done
# Reuse BengalOS' authenticated hardware archive, without its UI metapackage.
cp -a mkosi.profiles/phosh mkosi.profiles/tuxphone
cd mkosi.profiles/tuxphone
cp "$mobile/profile" mkosi.conf
mkdir -p mkosi.pkgmngr/etc/apt/preferences.d
# The BengalOS build of systemd-container includes updatectl and sysupdated.
# Keep the entire systemd family on a consistent version.
cat >mkosi.pkgmngr/etc/apt/preferences.d/tuxphone <<'PIN'
Package: *
Pin: origin "deb.phosh.mobi"
Pin-Priority: 990

PIN
mkdir -p mkosi.postinst.d
install -Dm755 "$mobile/install.chroot" mkosi.postinst.d/095-session.chroot
# Install the separately version-pinned native update client in every device image.
cat >mkosi.postinst.d/096-tuxphone-update.chroot <<'UPDATE'
#!/bin/sh
set -eu
deb=/tmp/tuxphone-update.deb
test -s "$deb"
dpkg -i "$deb"
rm -f "$deb"
test -x /usr/bin/tuxphone-update
dpkg-query -W -f='${Status} ${Version} ${Architecture}' tuxphone-update | grep -Fx 'install ok installed 0.1.0~alpha1 arm64'
test -s /usr/share/applications/ch.spacefun.tuxphone-update.desktop
test -s /usr/share/metainfo/ch.spacefun.tuxphone-update.metainfo.xml
test -L /usr/lib/systemd/user/timers.target.wants/tuxphone-update-check.timer
systemd-analyze verify /usr/lib/systemd/user/tuxphone-update-check.service /usr/lib/systemd/user/tuxphone-update-check.timer
UPDATE
chmod 755 mkosi.postinst.d/096-tuxphone-update.chroot
share=mkosi.extra/usr/share/tuxphone
lib=mkosi.extra/usr/lib
units=$lib/systemd/user
mkdir -p "$share" "$units/graphical-session.target.wants" "$lib/tuxphone" "$lib/systemd/system"
# Ship the verified remote descriptor so first-run registration is offline.
curl -fsSL --retry 3 https://dl.flathub.org/repo/flathub.flatpakrepo -o "$share/flathub.flatpakrepo"
echo "3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a  $share/flathub.flatpakrepo" | sha256sum -c -
install -m644 "$mobile"/{test_regional.py,regional.py,keyboards.json,messages.json,account.py,palette.py,welcome.py,Welcome.qml,languages.json,patch_lockscreen.py,solar-system.jpg,transition-spinner.svg,CREDITS} "$lib/tuxphone/"
install -m755 "$mobile/greeter" "$mobile/run-welcome" "$mobile/wizard" "$mobile/session" "$lib/tuxphone/"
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
cat >mkosi.extra/etc/xdg/kscreenlockerrc <<'LOCK'
[Greeter]
WallpaperPlugin=org.kde.image

[Greeter][Wallpaper][org.kde.image][General]
Image=file:///usr/lib/tuxphone/lockscreen.png
PreviewImage=file:///usr/lib/tuxphone/lockscreen.png
LOCK
mkdir -p "$lib/systemd/system-preset"
printf 'enable greetd.service\nenable systemd-homed.service\ndisable ssh.service\ndisable ssh.socket\n' > "$lib/systemd/system-preset/01-tuxphone.preset"
# Flathub is registered directly in the user session; remote-add stores
# the URL locally and does not download repository metadata.

test -s /usr/share/applications/ch.spacefun.tuxphone-update.desktop
test -s /usr/share/metainfo/ch.spacefun.tuxphone-update.metainfo.xml
test -L /usr/lib/systemd/user/timers.target.wants/tuxphone-update-check.timer
systemd-analyze verify /usr/lib/systemd/user/tuxphone-update-check.service /usr/lib/systemd/user/tuxphone-update-check.timer
UPDATE
chmod 755 mkosi.postinst.d/096-tuxphone-update.chroot
share=mkosi.extra/usr/share/tuxphone
lib=mkosi.extra/usr/lib
units=$lib/systemd/user
mkdir -p "$share" "$units/graphical-session.target.wants" "$lib/tuxphone" "$lib/systemd/system"
# Ship the verified remote descriptor so first-run registration is offline.
curl -fsSL --retry 3 https://dl.flathub.org/repo/flathub.flatpakrepo -o "$share/flathub.flatpakrepo"
echo "3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a  $share/flathub.flatpakrepo" | sha256sum -c -
install -m644 "$mobile"/{test_regional.py,regional.py,keyboards.json,messages.json,account.py,palette.py,welcome.py,Welcome.qml,languages.json,patch_lockscreen.py,solar-system.jpg,transition-spinner.svg,CREDITS} "$lib/tuxphone/"
install -m755 "$mobile/greeter" "$mobile/run-welcome" "$mobile/wizard" "$mobile/session" "$lib/tuxphone/"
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
cat >mkosi.extra/etc/xdg/kscreenlockerrc <<'LOCK'
[Greeter]
WallpaperPlugin=org.kde.image

[Greeter][Wallpaper][org.kde.image][General]
Image=file:///usr/lib/tuxphone/lockscreen.png
PreviewImage=file:///usr/lib/tuxphone/lockscreen.png
LOCK
mkdir -p "$lib/systemd/system-preset"
printf 'enable greetd.service\nenable systemd-homed.service\ndisable ssh.service\ndisable ssh.socket\n' > "$lib/systemd/system-preset/01-tuxphone.preset"
# Flathub is registered directly in the user session; remote-add stores
# the URL locally and does not download repository metadata.
