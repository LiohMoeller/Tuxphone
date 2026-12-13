# Tuxphone

[Deutsch](README.md) · English

Tuxphone is a touchscreen Linux phone operating system. It combines the native **KDE Plasma Mobile** Wayland session with an immutable Debian Sid system and [BengalOS device profiles](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/tree/98c9f9480a964c3e04e8d311a8a1222966c9ad61/docs/devices).

> [!WARNING]
> **Plasma Mobile test images.** The first target is the OnePlus 6 (enchilada). Check the approved build and back up your data before flashing. The hardware test covers booting on the phone, calls and the camera.

## First start

Choose a username of 2 to 24 lowercase letters and digits, starting with a letter. Enter and confirm a PIN of 4 to 16 digits using the on-screen keys. We recommend at least eight random digits. The PIN is your account password and protects your systemd-homed encrypted home. Keep it somewhere safe.

After sign-in, the native Plasma Mobile setup assistant guides you through the remaining settings. To try Plasma Keyboard, tap a text field such as the search box in Discover.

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
| Debian or Ubuntu | `sudo apt install qemu-system-arm qemu-system-gui qemu-efi-aarch64 unzip` |
| Arch Linux | `sudo pacman -Syu qemu-full edk2-aarch64 unzip` |
| Fedora | `sudo dnf install qemu-system-aarch64 qemu-ui-gtk edk2-aarch64 unzip` |

Sign in to GitHub and download `Tuxphone-qemu-arm64.zip` from a successful [Plasma Mobile QEMU run](https://github.com/LiohMoeller/Tuxphone/actions/workflows/qemu.yml) for the version you want to test. Open a terminal in your download folder and run the commands below.

```sh
unzip Tuxphone-qemu-arm64.zip -d Tuxphone-QEMU
cd Tuxphone-QEMU
sha256sum -c SHA256SUMS
```

Once all checks report `OK`, start the VM as your regular user.

```sh
bash start.sh
```

If the script cannot find your ARM64 UEFI firmware, run `QEMU_EFI=/path/to/QEMU_EFI.fd bash start.sh`. Let «Tuxphone Preview» start from the boot menu. Use a separate test PIN. The VM discards all changes when you close it.

The VM can check boot and sign-in. Check cellular service, the camera, haptics and the physical touchscreen on the phone. The QCOW2 image is for QEMU only.

## Install Tuxphone on a OnePlus 6

> [!IMPORTANT]
> **Earlier builds up to and including `541bcb9` from 13 December 2026 can leave OnePlus 6 fastboot hanging because of long GPT partition names. Use a build that passes the «GPT labels are shorter than 25 UTF-16 code units» check.**

Use an approved workflow run with both the signed OnePlus 6 build and the QEMU sign-in and system update test passing. This guide is for the **OnePlus 6 (enchilada)** only. The OnePlus 6T requires its own U-Boot image.

### 1. Prepare your phone and computer

Installation erases the installed system and the phone's data. Back up your files off the phone and check that you can open them. Keep a recovery image and instructions for your current OS and the OnePlus 6 ready before starting. Restoring Android can require restoring the original boot and DTBO images and formatting `userdata`. Both boot slots share the data partition, so switching slots cannot recover your files.

Charge the phone, use a reliable USB data cable and check that the bootloader is unlocked. On Debian or Ubuntu:

```sh
sudo apt install fastboot unzip xz-utils android-sdk-libsparse-utils gdisk
mkdir -p ~/Tuxphone
cd ~/Tuxphone
```

On RHEL 10, you can use `fastboot` from the [Android SDK Platform-Tools for Linux](https://developer.android.com/tools/releases/platform-tools).

### 2. Download and verify the two archives

Start with an empty `~/Tuxphone` directory and keep the approved commit ID, exact image filename and SHA-256 at hand.

- **System image**. Sign in to GitHub and open the approved [signed Plasma image workflow run](https://github.com/LiohMoeller/Tuxphone/actions/workflows/preview.yml). Download `Tuxphone-Plasma-sdm845-OTA-flash.zip` under «Artifacts».
- **Bootloader**. Download the [pinned Tauchgang U-Boot archive for OnePlus 6](https://gitlab.nura.eco/tauchgang/u-boot/-/jobs/1616175/artifacts/download?file_type=archive) as `artifacts.zip`. The `build-oneplus-enchilada` job built it from commit `d5ce38a0f2664630c36ff9714c36bc8676489b9c`.

```sh
unzip Tuxphone-Plasma-sdm845-OTA-flash.zip
unzip -j artifacts.zip binaries/u-boot-oneplus-enchilada.img
sha256sum -c SHA256SUMS
echo '9ecf774f90c98c607ebe60a5b128f06ad09a22eb736c7976f09cf4ac797b8ae3  u-boot-oneplus-enchilada.img' | sha256sum -c -
```

Continue once every checksum reports `OK` and the compressed image filename and SHA-256 match the approved build. The «phone» job log shows the GPT checks. To validate the Android Sparse image and its GPT, replace the example filename with that build's exact name. This check needs additional disk space for the expanded image.

```sh
image=Tuxphone_YYYYMMDDHHMMSS.img
xz -dk "$image.xz"
simg2img "$image" "$image.raw"
loop=$(sudo losetup --find --show --read-only --sector-size 4096 "$image.raw")
sudo sgdisk --verify "$loop"
sudo losetup --detach "$loop"
```

Continue when `sgdisk` reports «No problems found». Fastboot uses `"$image"`, the Android Sparse file. The `"$image.raw"` copy is for GPT verification.

### 3. Check Fastboot and the active slot

Power off the phone. Hold Volume Up and Power until bootloader Fastboot opens, then connect the phone by USB.

```sh
fastboot --version
fastboot devices
fastboot getvar product
fastboot getvar unlocked
fastboot getvar is-userspace
fastboot getvar current-slot
fastboot getvar has-slot:boot
fastboot getvar partition-size:userdata
fastboot getvar max-download-size
```

Check that exactly one OnePlus 6 (enchilada) is connected and the bootloader is unlocked. The active slot must be `a` or `b`. Use bootloader Fastboot. If `is-userspace` reports `yes`, you are in Fastbootd. Some OnePlus bootloaders report «Variable Not found» for this variable. Confirm the mode on the phone's screen. Check that `userdata` can hold the expanded image size shown in the workflow log and that Fastboot's download limit supports 100 MiB chunks. Stop if the results are unclear.

### 4. Flash after confirming the data wipe

**The following commands overwrite the phone.** Confirm that you want to install the approved build on this device and erase its data. Run only the commands for the active slot. Wait for `OKAY` after every command and stop on any error.

For slot **a**:

```sh
fastboot flash boot_a u-boot-oneplus-enchilada.img
```

For slot **b**:

```sh
fastboot flash boot_b u-boot-oneplus-enchilada.img
```

For either slot, keep the cable connected and run:

```sh
fastboot erase dtbo
fastboot -S 100M flash userdata "$image"
fastboot reboot
```

## Apps and updates

Tuxphone includes the complete Plasma Mobile phone profile, including Dialer, Contacts, Spacebar, Angelfish, the camera, calendar, KDE Connect, media apps and games. **Discover** installs and updates Flatpaks in your user account. Flathub is set up for your account at the first graphical login. Waydroid and LXC are included for running Android apps. Waydroid setup still needs testing on the listed devices.

The [signed Plasma image workflow](https://github.com/LiohMoeller/Tuxphone/actions/workflows/preview.yml) builds for the OnePlus 6 on development pushes, when started manually, and on Mondays on the default branch. The Plasma test channel uses a dedicated signing key. A build can be published to the new GitHub release channel after the QEMU update test passes and publication is explicitly selected. The first signed phone image already includes the channel. OS updates are tested with `updatectl` on the phone. Discover updates Flatpaks. Its graphical OS update integration is still in development.

## Help and licences

[Report an issue](https://github.com/LiohMoeller/Tuxphone/issues) with the device model, image version and error message. Remove serial numbers and personal data before sharing logs.

The space wallpaper comes from [VibeOS](https://github.com/pulpoff/vibeos/tree/139584dd7b3d419205fc740a26451b8d6788d8ea/vibeos-launcher/parallax/solar-system). [Image credits and licence](mobile/CREDITS).
