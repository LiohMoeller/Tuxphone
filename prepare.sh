#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
project=$PWD
pin=98c9f9480a964c3e04e8d311a8a1222966c9ad61
mkdir work
git clone --no-checkout "${RECIPES:-https://salsa.debian.org/BengalOS-team/bengalos-recipes.git}" work/base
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
sed -i -e 's/ImageId=BengalOS/ImageId=Tuxphone/' -e '/^RootPassword=/d' -e 's/bengalos-splash/tuxphone/' -e '/^        bengalos-base$/a\        waydroid' mkosi.conf
sed -i -e 's/Phosh BengalOS roaming/Tuxphone Preview/' -e 's/Phosh BengalOS/Tuxphone/' -e 's/^ID=bengalos/ID=tuxphone/' -e 's|^HOME_URL=.*|HOME_URL="https://github.com/LiohMoeller/Tuxphone"|' -e 's|^\(SUPPORT_URL\|BUG_REPORT_URL\)=.*|\1="https://github.com/LiohMoeller/Tuxphone/issues"|' mkosi.postinst.d/004-os-release.sh.chroot
cat >mkosi.postinst.d/005-motd.sh.chroot <<'MOTD'
#!/bin/sh
set -eu
echo 'Tuxphone Preview' >/etc/motd
MOTD
sed -i 's/^Theme=phosh/Theme=spinner/' mkosi.extra/usr/share/plymouth/plymouthd.defaults mkosi.initrd.conf/mkosi.extra/etc/plymouth/plymouthd.conf
# Preview builds have disposable keys. Do not follow upstream system updates.
rm mkosi.profiles/image-immutable/mkosi.extra/usr/lib/sysupdate.d/*.{feature,transfer}
rm mkosi.extra/usr/lib/systemd/import-pubring.pgp
# Main image includes Waydroid directly. Skip upstream optional sysext overlays.
mv mkosi.images ../../unused-images
grep -qx '        waydroid' mkosi.conf
grep -qx 'ImageId=Tuxphone' mkosi.conf
test -s ../splash/tuxphone.bmp
# Retain the mobile hardware package source, use GNOME + VibeOS for the session.
cp -a mkosi.profiles/phosh mkosi.profiles/tuxphone
cd mkosi.profiles/tuxphone
cat >mkosi.conf <<'CONF'
[Content]
Packages=
        gdm3
        flatpak
        gnome-initial-setup
        vibeos
        vibeos-session
        python3-gi
        gir1.2-gtk-4.0
        vibeos-launcher
        vibeos-parallax-solar-system
        modemmanager
        network-manager
        pipewire-audio
        feedbackd
        polkitd
CONF
curl -fsSL --retry 3 https://raw.githubusercontent.com/pulpoff/vibeos/139584dd7b3d419205fc740a26451b8d6788d8ea/archive/vibeos-archive-keyring.gpg -o archive.gpg
echo '0fac990ea794833aa194bb0e966d2303e55cbf60882548276da7c9ca9af1ecae  archive.gpg' | sha256sum -c -
{
  echo 'Types: deb'
  echo 'URIs: https://vibeos.top/apt'
  echo 'Suites: forky'
  echo 'Components: main system'
  echo 'Signed-By:'
  gpg --enarmor <archive.gpg | sed -e 's/PGP ARMORED FILE/PGP PUBLIC KEY BLOCK/g' -e '/^Comment:/d' -e 's/^$/./' -e 's/^/ /'
} >mkosi.pkgmngr/etc/apt/sources.list.d/vibeos.sources
mkdir -p mkosi.postinst.d
cat >mkosi.postinst.d/095-session.chroot <<'SESSION'
#!/bin/sh
set -eu
test -s /usr/share/wayland-sessions/vibeos.desktop
for entry in /usr/share/wayland-sessions/vibeos.desktop /usr/share/gnome-session/sessions/vibeos.session; do
  if test -f "$entry"; then sed -i -E "s/^Name(\\[[^]]+\\])?=VibeOS$/Name\\1=TuxOS/" "$entry"; fi
done
test -x /usr/bin/tuxos-store
test ! -e /usr/bin/vibeos-software
test ! -e /usr/bin/vibeos-installer
test -x /usr/bin/waydroid
while read -r pkg expected; do
  actual=$(dpkg-query -W -f='${Version}' "$pkg")
  echo "$pkg upstream=$expected installed=$actual"
  test "$actual" = "$expected" || exit 1
done </usr/share/tuxphone/upstream.txt
test -s /usr/share/applications/Waydroid.desktop
mkdir -p /etc/gdm3
printf '[daemon]\nDefaultSession=vibeos.desktop\n' >/etc/gdm3/daemon.conf
systemctl enable gdm3.service
SESSION
chmod +x mkosi.postinst.d/095-session.chroot
printf "\nL? /etc/gdm3\nL? /etc/X11/default-display-manager\n" >>../image-immutable/mkosi.extra/usr/lib/tmpfiles.d/bengalos-etc.conf
share=mkosi.extra/usr/share/tuxphone
units=mkosi.extra/usr/lib/systemd/user
mkdir -p "$share" "$units/graphical-session.target.wants"
"$project/tools/upstream.sh" archive.gpg >"$share/upstream.txt"
cat "$share/upstream.txt"
curl -fsSL --retry 3 https://dl.flathub.org/repo/flathub.flatpakrepo -o "$share/flathub.flatpakrepo"
echo "3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a  $share/flathub.flatpakrepo" | sha256sum -c -
cat >"$units/tuxphone-flathub.service" <<'UNIT'
[Unit]
Description=Set up Flathub for this user
ConditionUser=!@system
ConditionPathExists=!%h/.local/state/tuxphone/flathub-ready

[Service]
Type=oneshot
ExecStart=/usr/bin/flatpak remote-add --user --if-not-exists --from flathub /usr/share/tuxphone/flathub.flatpakrepo
ExecStart=/usr/bin/mkdir -p %h/.local/state/tuxphone
ExecStart=/usr/bin/touch %h/.local/state/tuxphone/flathub-ready
UNIT
ln -s ../tuxphone-flathub.service "$units/graphical-session.target.wants/"
mkdir -p mkosi.pkgmngr/etc/apt/preferences.d
cat >mkosi.pkgmngr/etc/apt/preferences.d/tuxos-store <<'PIN'
Package: vibeos-software vibeos-installer gnome-software
Pin: version *
Pin-Priority: -1
PIN
src=$project/store
install -Dm755 "$src/software.py" mkosi.extra/usr/bin/tuxos-store
install -Dm644 "$src/software.css" "$share/software.css"
install -Dm644 "$src/vibeos.Software.desktop.in" mkosi.extra/usr/share/applications/org.tuxphone.Store.desktop
install -Dm644 "$src/vibeos.Software.svg" mkosi.extra/usr/share/icons/hicolor/scalable/apps/org.tuxphone.Store.svg
install -Dm644 "$src/LICENSE.upstream" mkosi.extra/usr/share/doc/tuxos-store/copyright
