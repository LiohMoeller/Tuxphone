#!/bin/sh
set -eu
profile=${1:?Specify the SDM670 profile}
test "$(basename "$profile")" = device-sdm670
src=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
mkdir -p "$profile/mkosi.extra" "$profile/mkosi.postinst.d"
cp -a "$src/extra/." "$profile/mkosi.extra/"
install -m755 "$src/verify.chroot" "$profile/mkosi.postinst.d/096-tuxphone-sargo-sensors.chroot"
