# Tuxphone

[Deutsch](README.md) · English · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Nederlands](README.nl.md) · [Português](README.pt.md) · [日本語](README.ja.md)

Tuxphone is a touchscreen Linux phone operating system. It combines the native **KDE Plasma Mobile** Wayland session with an immutable Debian Sid system and [BengalOS device profiles](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/tree/98c9f9480a964c3e04e8d311a8a1222966c9ad61/docs/devices). Use Discover to install additional apps as Flatpaks in your user account. Your home directory is encrypted with LUKS2.

## Devices and images

The following devices are currently supported or under development.

| Device | Image profile | Status |
| --- | --- | --- |
| OnePlus 6 (enchilada) | `sdm845` | Preview |
| Google Pixel 3a (sargo) | `sdm670` | Preview |
| Fairphone 5 (fp5) | `sc7280` | In development |
| SHIFTphone 8 (otter) | `sc7280` | In development |

## Install Tuxphone with the graphical installer

Use the graphical [TuxPhone Installer](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest). It downloads your chosen Tuxphone version from GitHub, verifies the image and guides you through installation. You do not need to download or extract the phone image yourself.

> [!WARNING]
> The installer is experimental alpha software. If it only detects your phone or lists no compatible preview, stop here. **Installing Tuxphone erases all user data on the phone.** Back up your data elsewhere and have a recovery image ready.

### Download the installer

[Latest installer and checksums](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest)

[Linux AppImage](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-x86_64.AppImage) · [Debian / Ubuntu DEB](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/tuxphone-installer_amd64.deb) · [Windows EXE](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-Windows-x64.exe) · [macOS Intel ZIP](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-macOS-x64.zip)

Make sure you have at least **7 GB of free space** on your computer. ADB and Fastboot are included with the installer. Before you open it, compare the downloaded file's checksum with the one linked above.

- **Linux** (64-bit Intel or AMD): Make the AppImage executable and open it directly. On Debian or Ubuntu, you can install the DEB package instead; this may require administrator permissions. Afterwards, launch the TuxPhone Installer as your regular user, not with `sudo`.
- **Windows** (64-bit Intel or AMD): Open the downloaded EXE file. Windows SmartScreen may display a warning when you first run it.
- **macOS** (Intel Mac): Extract the ZIP file and open the app. macOS may warn that the developer cannot be verified.

The Windows and macOS versions are not digitally signed yet. Take extra care to verify their checksums before opening the installer.

### 1. Connect your phone

Open the installer, select **English** and connect just one phone using a USB data cable.

- **If Android is running**, enable **USB debugging** in Developer options and authorise the computer on your phone. Click **Detect device**, then **Reboot to Fastboot**.
- **When the Fastboot menu appears**, click **Detect device**, even if you already did this in Android.

*Example with simulated device, release and progress data.*

![Welcome screen with the Detect device button](docs/installer/en/1.png)

<details>
<summary>The installer cannot detect my phone</summary>

First check that your USB cable supports data transfer. If Android is running, accept the USB debugging prompt on your phone.

- **Debian and Ubuntu** – If your account lacks USB permissions, the `android-sdk-platform-tools-common` package can help. It provides USB access rules for Android devices.
- **Windows** – Check Device Manager for a missing USB driver. If needed, use the appropriate driver from your phone manufacturer.

</details>

### 2. Select your model

The screenshots show an installation on a OnePlus 6. If Fastboot reports only the chipset, such as `SDM845`, check the exact model on your phone. Click the matching entry. **The OnePlus 6T and Pixel 3a XL are unsupported.** Stop here if your model is missing.

![Model selection showing the OnePlus 6 for the SDM845 chipset](docs/installer/en/2.png)

### 3. Confirm the model and prepare U-Boot

Type the model name exactly as shown, for example `OnePlus 6`. Tuxphone needs U-Boot to start. Leave **Install U-Boot (first installation)** selected. Clear the checkbox only if the same U-Boot version is already installed in the active boot slot. Click **Select version**.

![Model name entered with the option to install U-Boot selected](docs/installer/en/3.png)

### 4. Select a version

The installer selects the latest compatible preview by default. Your version number may differ from the screenshot. Read **What's new** to see what changed. Click **Refresh** to reload the list or use the drop-down menu to select an older preview.

![Version selector showing the recommended preview and its release notes](docs/installer/en/4.png)

### 5. Download and verify the system

Click **Next**. The installer downloads the system to your computer, verifies the checksum and extracts the image. Please keep the USB cable connected. Depending on your internet connection, the download may take several minutes. Nothing is written to your phone at this stage.

On Linux, the installer temporarily stores the files in `~/.cache/tuxphone-installer` (or `$XDG_CACHE_HOME/tuxphone-installer` if configured). If there is not enough space there or the folder cannot be used, it uses the system's temporary directory, usually `/tmp`. When you quit the installer normally, the downloaded and extracted files are removed.

![Progress bar while the installer downloads the system](docs/installer/en/5.png)

### 6. Unlock the bootloader if needed

If the bootloader is locked, enable OEM unlocking in Android developer options first. Enabling this setting alone does not erase any data. **Confirming the bootloader unlock on the phone may trigger a factory reset.** Type `UNLOCK` in the installer, click **Review unlock**, follow the instructions on the phone and detect the device again in Fastboot.

### 7. Confirm installation

Review the version, model and, if installing U-Boot, the target slot. Stop if any details are unclear or Fastboot reports an error. If the bootloader was already unlocked, you can review this summary without writing to the phone.

Select **Data backed up and phone verified**, type `FLASH` and click **Start installation**. Installation starts only after the final confirmation. Keep the USB cable connected until the phone restarts.

<details>
<summary>Fastboot hangs on Linux with TLP</summary>

**If Fastboot hangs after a pause on Linux with TLP**, check `sudo tlp-stat -u` while the phone is in Fastboot. If its entry shows `control = auto`, add its USB ID to the [TLP autosuspend exclusions](https://linrunner.de/tlp/settings/usb.html#usb-denylist). For example, if the ID is `18d1:d00d` and no list exists, put `USB_DENYLIST="18d1:d00d"` in `/etc/tlp.d/99-fastboot.conf`. Preserve existing IDs by extending the active list. Run `sudo tlp start`, reconnect the phone and check for `control = on`. Wait a few seconds, then select **Detect device** again. Stop if communication remains unreliable.

</details>

## First start

The phone boots automatically after flashing. It may restart once more during the first startup. Leave the phone on and wait for the setup wizard. Plasma Mobile opens after setup.

1. Enter your full name.
2. The setup assistant suggests a username based on your full name. You can accept or change the suggestion. The username must be 2 to 24 characters long. Start with a lowercase letter from `a` to `z`, then use only lowercase letters (`a`–`z`) and digits (`0`–`9`).
3. Choose a PIN of 4 to 16 digits. We recommend at least eight random digits.
4. Enter the same PIN again to confirm it.

The PIN is your account password and protects your systemd-homed encrypted home. Keep it somewhere safe.

After sign-in, the Plasma Mobile setup assistant guides you through the remaining settings.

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

## Apps and updates

Tuxphone includes the complete Plasma Mobile phone profile, including Dialer, Contacts, Spacebar, Angelfish, the camera, calendar, KDE Connect and media apps. **Discover** installs and updates Flatpaks in your user account. Flathub is set up for your account at the first graphical login. Waydroid and LXC are included for running Android apps. Waydroid setup still needs testing on the listed devices.

The [signed Plasma image workflow](https://github.com/LiohMoeller/Tuxphone/actions/workflows/preview.yml) builds images for all three platforms on relevant changes, when started manually, and every Monday on the default branch. System updates appear in the Preview channel after testing and approval.

In a terminal, run `updatectl check` to check for system updates and `updatectl update` to install them. Use Discover to update Flatpak apps.

## Help and licences

[Report an issue](https://github.com/LiohMoeller/Tuxphone/issues) with the device model, image version and error message. Remove serial numbers and personal data before sharing logs.

The space wallpaper comes from [VibeOS](https://github.com/pulpoff/vibeos/tree/139584dd7b3d419205fc740a26451b8d6788d8ea/vibeos-launcher/parallax/solar-system). [Image credits and licence](mobile/CREDITS).
