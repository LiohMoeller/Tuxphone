# Tuxphone

[Deutsch](README.md) · English

Tuxphone is a touchscreen Linux phone operating system. It combines the native **KDE Plasma Mobile** Wayland session with an immutable Debian Sid system and [BengalOS device profiles](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/tree/98c9f9480a964c3e04e8d311a8a1222966c9ad61/docs/devices). Use Discover to install additional apps as Flatpaks in your user account. Your home directory is encrypted with LUKS2.

> [!WARNING]
> The first target is the OnePlus 6 (enchilada). Check the approved build and back up your data before flashing. The hardware test covers booting on the phone, calls and the camera.

## First start

The OnePlus 6 boots automatically after flashing. It may restart once more during the first startup. Leave the phone on and wait for the setup wizard. Plasma Mobile opens after setup.

1. Enter your full name.
2. The setup assistant suggests a username based on your full name. You can accept or change the suggestion. The username must be 2 to 24 characters long. Start with a lowercase letter from `a` to `z`, then use only lowercase letters (`a`–`z`) and digits (`0`–`9`).
3. Choose a PIN of 4 to 16 digits. We recommend at least eight random digits.
4. Enter the same PIN again to confirm it.

The PIN is your account password and protects your systemd-homed encrypted home. Keep it somewhere safe.

After sign-in, the Plasma Mobile setup assistant guides you through the remaining settings.

## Devices

| Device | Image profile | Status |
| --- | --- | --- |
| OnePlus 6 (enchilada) | `sdm845` | First test device |
| Google Pixel 3 and SHIFT6mq | `sdm845` | Experimental |
| Google Pixel 3a | `sdm670` | Testing pending |
| Fairphone 5 and SHIFTphone 8 | `sc7280` | In development |

## Try Tuxphone in QEMU

The ARM64 QEMU image lets you try setup and the mobile session on a computer. The VM uses 4 GiB of RAM and a virtual disk that grows as needed, up to 40 GiB. Emulating ARM64 on an Intel or AMD computer can make the first boot take several minutes.

| Distribution | Install command |
| --- | --- |
| Debian or Ubuntu | `sudo apt install qemu-system-arm qemu-system-gui qemu-efi-aarch64 curl` |
| Arch Linux | `sudo pacman -Syu qemu-full edk2-aarch64 curl` |
| Fedora | `sudo dnf install qemu-system-aarch64 qemu-ui-gtk edk2-aarch64 curl` |

Paste this block into your terminal. It downloads the QEMU image from the [latest release](https://github.com/LiohMoeller/Tuxphone/releases/latest), verifies its SHA-256 checksums and starts the VM. Running it again reuses the download for the same release.

```bash
(
  set -euo pipefail
  repo=LiohMoeller/Tuxphone
  tag=$(curl -fsSL "https://api.github.com/repos/$repo/releases/latest" |
    sed -nE 's/^[[:space:]]*"tag_name":[[:space:]]*"(oneplus6-test-[0-9]+-[0-9]+)".*/\1/p')
  [[ -n "$tag" ]] || { echo 'No Tuxphone release found.' >&2; exit 1; }
  launcher=$(mktemp)
  trap 'rm -f -- "$launcher"' EXIT
  curl -fsSL "https://github.com/$repo/releases/download/$tag/start-qemu.sh" -o "$launcher"
  bash "$launcher" "$tag"
)
```

If the script cannot find your ARM64 UEFI firmware, run `export QEMU_EFI=/path/to/QEMU_EFI.fd` before the start block. Let «Tuxphone Preview» start from the boot menu. Use a separate test PIN. The VM discards all changes when you close it.

The VM can check boot and sign-in. Check cellular service, the camera, haptics and the physical touchscreen on the phone. The QCOW2 image is for QEMU only.

## Install Tuxphone on a OnePlus 6

This guide is for the **OnePlus 6 (enchilada)**. Flashing erases the installed system and all data. Back up your data off the phone and keep a recovery image ready.

### 1. Set up Fastboot

On Debian or Ubuntu, run `sudo apt install fastboot curl xz-utils unzip`. On RHEL 10, install `curl`, `xz` and `unzip` with `dnf`. Extract the [Android SDK Platform-Tools for Linux](https://developer.android.com/tools/releases/platform-tools) to your home directory and run `export PATH="$HOME/platform-tools:$PATH"`. You can also use the Platform-Tools on other Linux distributions.

Power off the phone, hold **Volume Up + Power**, and connect it by USB in bootloader Fastboot.

Install `python3` for GPT validation. Connect only the OnePlus 6. Check the displayed serial and type `OnePlus 6` to confirm the model. Model detection is manual. The OnePlus 6T is unsupported. The installer verifies the unlock status and asks for the displayed slot `a` or `b` only when installing U-Boot. Enter it once before the download. The installer rechecks it automatically afterwards and stops if it changed. For read-only diagnostics replace `bash "$installer" "$tag"` below with `bash "$installer" --check`. Stop if Fastboot reports an error. Verify the model and serial before typing `FLASH`. Even when skipping U-Boot, confirming with `FLASH` erases `dtbo` and overwrites `userdata`. All user data will be lost.

If the bootloader is locked, enable **OEM unlocking** in Android's developer options. Return to Fastboot, run `sudo "$(command -v fastboot)" oem unlock` and confirm on the phone. **Unlocking erases all data.** Return to Fastboot after the reset.

**If Fastboot hangs after a pause on Linux with TLP**, check `sudo tlp-stat -u` while the phone is in Fastboot. If its entry shows `control = auto`, add its USB ID to the [TLP autosuspend exclusions](https://linrunner.de/tlp/settings/usb.html#usb-denylist). For example, if the ID is `18d1:d00d` and no list exists, put `USB_DENYLIST="18d1:d00d"` in `/etc/tlp.d/99-fastboot.conf`. Preserve existing IDs by extending the active list. Run `sudo tlp start`, reconnect the phone and check for `control = on`. Repeat `--check` after a few seconds. Stop if communication remains unreliable.

### 2. Flash the latest build

The block downloads the [latest OnePlus 6 preview](https://github.com/LiohMoeller/Tuxphone/releases/latest), combines the image parts and verifies the SHA-256. Tuxphone needs U-Boot to start. For a first installation, press Enter or type `y` at `Install U-Boot? [Y/n]`. This replaces the boot image in the active slot. Choose `n` only if that slot already contains a compatible U-Boot. Keep the USB cable connected until the phone reboots.

```bash
(
  set -euo pipefail
  repo=LiohMoeller/Tuxphone
  tag=$(curl -fsSL "https://api.github.com/repos/$repo/releases/latest" |
    sed -nE 's/^[[:space:]]*"tag_name":[[:space:]]*"(oneplus6-(preview|test)-[0-9]+-[0-9]+)".*/\1/p')
  [[ -n "$tag" ]] || { echo 'No OnePlus 6 release found.' >&2; exit 1; }
  installer=$(mktemp)
  trap 'rm -f -- "$installer"' EXIT
  curl -fsSL "https://raw.githubusercontent.com/$repo/main/tools/flash-oneplus6.sh" -o "$installer"
  printf '%s  %s\n' eb5fbd335a8c6442bf18dc3541f42249d45e9c5828322e7287727b6acb8d4925 "$installer" | sha256sum -c -
  bash -n "$installer"
  bash "$installer" "$tag"
)
```

## Apps and updates

Tuxphone includes the complete Plasma Mobile phone profile, including Dialer, Contacts, Spacebar, Angelfish, the camera, calendar, KDE Connect, media apps and games. **Discover** installs and updates Flatpaks in your user account. Flathub is set up for your account at the first graphical login. Waydroid and LXC are included for running Android apps. Waydroid setup still needs testing on the listed devices.

The [signed Plasma image workflow](https://github.com/LiohMoeller/Tuxphone/actions/workflows/preview.yml) builds new OnePlus 6 images on development pushes, when started manually, and every Monday on the default branch. System updates appear in the Preview channel after testing and approval.

In a terminal, run `updatectl check` to check for system updates and `updatectl update` to install them. Use Discover to update Flatpak apps.

## Help and licences

[Report an issue](https://github.com/LiohMoeller/Tuxphone/issues) with the device model, image version and error message. Remove serial numbers and personal data before sharing logs.

The space wallpaper comes from [VibeOS](https://github.com/pulpoff/vibeos/tree/139584dd7b3d419205fc740a26451b8d6788d8ea/vibeos-launcher/parallax/solar-system). [Image credits and licence](mobile/CREDITS).
