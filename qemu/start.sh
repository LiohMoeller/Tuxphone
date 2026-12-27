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
# Hosted ARM runners are native ARM64, but KVM may not be exposed.
# Probe the actual machine and CPU initialization rather than assuming that
# qemu -accel help or the presence of /dev/kvm guarantees usability.
vcpus=2
ram=4096
# The four-vCPU/6GiB preview benchmark passed on a standard ARM runner.
# Keep interactive downloads and OTA tests on their verified defaults.
if [[ ${1:-} == --test && ${TUXPHONE_FAST_PREVIEW_TEST:-} == 1 && -z ${TUXPHONE_OTA_DISK:-} ]]; then
  if (( $(nproc) >= 4 )) && [[ $(awk '/^MemTotal:/ {print $2}' /proc/meminfo) -ge 10485760 ]]; then
    vcpus=4
    ram=6144
  else
    echo 'Preview test runner lacks spare capacity; using default resources.' >&2
  fi
fi
accel=tcg
cpu=cortex-a76
if [[ $(uname -m) == aarch64 && -r /dev/kvm && -w /dev/kvm ]] && command -v timeout >/dev/null; then
  if timeout 5s qemu-system-aarch64 -machine virt,gic-version=3,accel=kvm \
      -cpu host -smp "$vcpus" -m "$ram" -S -nodefaults -display none -monitor none -serial none \
      > /dev/null 2>&1; then
    : # A probe must stay running until timeout, not exit normally.
  elif [[ $? == 124 ]]; then
    accel=kvm
    cpu=host
  fi
fi
echo "QEMU accelerator=$accel cpu=$cpu host=$(uname -m) vcpus=$vcpus RAM=${ram}MiB" >&2
args=(-machine "virt,gic-version=3,accel=$accel" -cpu "$cpu" -smp "$vcpus" -m "$ram"
      -bios "$QEMU_EFI" -monitor none
      -drive "if=none,id=os,file=$disk,format=qcow2,snapshot=on"
      -device "virtio-blk-pci,drive=os" -device virtio-rng-pci
      -device "virtio-gpu-pci,xres=720,yres=1280"
      -device qemu-xhci -device usb-tablet)
case "${1:-}" in
  '') args+=(-device usb-kbd -display "gtk,zoom-to-fit=on" -serial stdio -netdev "user,id=net0" -device "virtio-net-pci,netdev=net0,romfile=") ;;
  --test)
    : "${QGA_SOCKET:?Use the boot test runner}"
    # Exercise Linux evdev keycodes directly, including KEY_POWER.
    args+=(-device virtio-keyboard-pci -display none -serial stdio -nic none -device virtio-multitouch-pci
           -qmp "unix:$QGA_SOCKET.qmp,server=on,wait=off"
           -device pcie-root-port,id=qa-gpt-port,chassis=42,slot=15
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
