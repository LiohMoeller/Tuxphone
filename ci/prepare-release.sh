#!/bin/bash
# Prepare independent, verified uploads. No token or release writes in this step.
set -euo pipefail

prepare_phone() (
    local soc=$1 dir=$2 image=Tuxphone-$3.img.xz prefix=$4
    mv -T "release-inputs/Tuxphone-Plasma-$soc-OTA-flash" "$dir"
    cd "$dir"
    sha256sum -c SHA256SUMS
    mv Tuxphone_[0-9]*.img.xz "$image"
    sha256sum "$image" >"${prefix}SHA256SUMS"
    split -b 1900M -d -a 2 "$image" "$image.part-"
    printf '%s\n' "$image".part-* >"${prefix}parts.txt"
)

prepare_qemu() (
    local dir=release-inputs/Tuxphone-qemu-arm64
    (cd "$dir" && sha256sum -c SHA256SUMS)
    tar -cf - -C "$dir" Tuxphone-qemu-arm64.qcow2 start.sh version.txt SHA256SUMS |
        split -b 1900M -d -a 2 - Tuxphone-qemu-arm64.tar.part-
    cat Tuxphone-qemu-arm64.tar.part-* | sha256sum | sed 's/  -$/  Tuxphone-qemu-arm64.tar/' >qemu-archive.sha256
    printf '%s\n' Tuxphone-qemu-arm64.tar.part-* >qemu-parts.txt
    cp qemu/download.sh start-qemu.sh
)

# Retain the existing client filenames. Check every exit status, including early failures.
prepare_phone sdm845 phone-test OnePlus6 '' & pids=("$!")
prepare_phone sdm670 pixel-test Pixel3a Pixel3a- & pids+=("$!")
prepare_phone sc7280 sc7280-test SC7280 SC7280- & pids+=("$!")
prepare_qemu & pids+=("$!")
status=0
for pid in "${pids[@]}"; do
    wait "$pid" || status=1
done
exit "$status"
