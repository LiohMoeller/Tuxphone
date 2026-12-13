#!/bin/bash
# Run from a downloaded artifact, without root or any phone attached.
set -euo pipefail
cd "$(dirname "$0")"
disk=Tuxphone-qemu-arm64.qcow2
test -s "$disk" || { echo "Missing $disk" >&2; exit 1; }
command -v qemu-system-aarch64 >/dev/null || { echo 'Install qemu-system-aarch64 with TCG support.' >&2; exit 1; }
if [[ -z ${QEMU_EFI:-} ]]; then
  for file in /usr/share/{qemu-efi-aarch64,edk2/aarch64,edk2-armvirt,edk2-armvirt/aarch64,qemu}/QEMU_EFI.fd \
              /usr/share/AAVMF/AAVMF_CODE.fd /usr/share/edk2/aarch64/QEMU_EFI-pflash.raw; do
    if [[ -s "$file" ]]; then QEMU_EFI=$file; break; fi
  done
fi
[[ -r ${QEMU_EFI:-} ]] || { echo 'Set QEMU_EFI to the ARM64 UEFI firmware file (QEMU_EFI.fd).' >&2; exit 1; }
args=(-machine "virt,gic-version=3,accel=tcg" -cpu cortex-a76 -smp 2 -m 4096
      -bios "$QEMU_EFI" -monitor none
      -drive "if=none,id=os,file=$disk,format=qcow2,snapshot=on"
      -device "virtio-blk-pci,drive=os" -device virtio-rng-pci
      -device "virtio-gpu-pci,xres=720,yres=1280"
      -device qemu-xhci -device usb-kbd -device usb-tablet)
case "${1:-}" in
  '') args+=(-display "gtk,zoom-to-fit=on" -serial stdio -netdev "user,id=net0" -device "virtio-net-pci,netdev=net0,romfile=") ;;
  --test)
    : "${QGA_SOCKET:?Use the boot test runner}"
    args+=(-display none -serial stdio -nic none -device virtio-multitouch-pci
           -qmp "unix:$QGA_SOCKET.qmp,server=on,wait=off"
           -device virtio-serial-pci -chardev "socket,id=qga,path=$QGA_SOCKET,server=on,wait=off"
           -device "virtserialport,chardev=qga,name=org.qemu.guest_agent.0")
    if [[ -n ${TUXPHONE_OTA_DISK:-} ]]; then
      args+=(-drive "if=none,id=feed,file=$TUXPHONE_OTA_DISK,format=raw,readonly=on"
             -device virtio-blk-pci,drive=feed)
    else
      args+=(-no-reboot)
    fi
    ;;
  *) echo 'Usage: bash start.sh' >&2; exit 2 ;;
esac
exec qemu-system-aarch64 "${args[@]}"
