#!/bin/bash
# Run in the disposable Debian builder, never install build dependencies in the image.
set -Eeuo pipefail
tools=$(realpath "$(dirname "$0")")
out=$PWD/mkosi.extra/usr/lib/tuxphone
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
apt-get install -y --no-install-recommends build-essential meson ninja-build pkg-config gperf \
    python3-jinja2 python3-pyelftools libcap-dev libmount-dev libblkid-dev \
    libcurl4-openssl-dev libssl-dev liblzma-dev zlib1g-dev libzstd-dev \
    libarchive-dev libseccomp-dev libacl1-dev libselinux1-dev libpam0g-dev \
    libkmod-dev libfdisk-dev liblz4-dev patchelf dpkg-dev
mkdir -p "$work/sources" "$work/lists/partial"
chmod 755 "$work"
sed 's/^Types: deb$/Types: deb deb-src/' \
    mkosi.pkgmngr/etc/apt/sources.list.d/phosh-nightly.sources >"$work/sources/phosh.sources"
cd "$work"
printf 'deb-src https://deb.debian.org/debian %s main\n' sid forky >sources/debian.list
opts=(-o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts="$work/sources"
      -o Dir::State::lists="$work/lists" -o Acquire::Retries=3)
apt-get "${opts[@]}" update --error-on=any
version=$(apt-cache "${opts[@]}" policy systemd-container | awk '/Candidate:/ {print $2}')
[[ "$version" == *bengalos* ]]
base=${version%%bengalos*}
# Prefer the matching nightly source. Some nightly mirrors publish binaries only.
apt-cache "${opts[@]}" showsrc systemd >available
if grep -Fxq "Version: $version" available; then
    source_version=$version
else
    source_version=$base
fi
apt-get "${opts[@]}" source --only-source "systemd=$source_version"
cd systemd-*/
test "$(dpkg-parsechangelog -S Version)" = "$source_version"
python3 "$tools/patch-pull.py"
meson setup build --prefix=/usr -Dmode=release -Dtests=false -Dman=disabled \
    -Dhtml=disabled -Defi=false -Dbootloader=disabled -Dimportd=enabled \
    -Dlibcurl=enabled -Dopenssl=enabled -Db_lto=false -Doptimization=1
ninja -C build -j"$(nproc)" systemd-pull
python3 "$tools/check-pull.py" "$PWD/build/systemd-pull"
strip --strip-unneeded build/systemd-pull
patchelf --set-rpath "/usr/lib/$(dpkg-architecture -qDEB_HOST_MULTIARCH)/systemd" build/systemd-pull
install -Dm755 build/systemd-pull "$out/systemd-pull"
printf '%s\n' "$version" >"$out/systemd-container.version"
