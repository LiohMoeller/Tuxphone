# Tuxphone package migration

Source: [Preview 255](https://github.com/LiohMoeller/Tuxphone/actions/runs/50362745733),
recipe [151051e](https://github.com/LiohMoeller/bengalos-recipes/tree/151051e208a9a488e008310164f1912cab713869).
The table records dpkg configuration during main image construction on the three devices and
the QEMU preview. It excludes the separate Forky build container, tools tree and initrd.
It is not a post-boot image inspection. A suffix identifies a review candidate, not proof of
which source patches were applied. The complete source diff of the historical nightlies
is not established. Do not promote on the strength of this table.

The former release priority 700 and origin priority 990 selected the entire Phosh archive.
Remove both and the Experimental source from the active profile. Keep the inline Phosh signing
key scoped to the hardware archive. Only mobile/package-exceptions lists permitted fallback
binaries and exit criteria. Sid wins over fallback versions. Tuxupdate comes from a separate
pinned release. The archive key is unrelated to the OTA key in channel.sh.

The build uses Debian systemd-container for systemd-sysupdate and systemd-pull.
As on TuxOS, enable the missing [D-Bus service](https://www.freedesktop.org/software/systemd/man/latest/systemd-sysupdated.service.html)
and updatectl from the matching [Debian source](https://tracker.debian.org/pkg/systemd)
only while both are not packaged together. Do not replace core binaries.
The version file and the package audit check this private ABI before shipping.
The old opt-in HTTP/1.1 override and alpha12 pull wrapper must stay disabled.

| Binary | Preview 255 | Profiles | Target policy | QEMU candidate |
|---|---|---|---|---|
| bengalos-base | 0.0.6+nb20261218.12412131 | 845, 670, 7280, VM | Sid, hardware fallback allowed | 0.0.6+nb20261219.12420741 |
| bengalos-firmware-qcom | 0.0.6+nb20261218.12412131 | 845, 670, 7280 | Sid, hardware fallback allowed | device only |
| bengalos-hw-support-qcom | 0.0.6+nb20261218.12412131 | 845, 670, 7280 | Sid, hardware fallback allowed | device only |
| bengalos-hw-support-qcom-initramfs | 0.0.6+nb20261218.12412131 | 845, 670, 7280 | Sid, hardware fallback allowed | device only |
| bengalos-kernel-sc7280 | 0.0.6+nb20261218.12412131 | 7280 | Sid, hardware fallback allowed | device only |
| bengalos-kernel-sdm670 | 0.0.6+nb20261218.12412131 | 670 | Sid, hardware fallback allowed | device only |
| bengalos-kernel-sdm845 | 0.0.6+nb20261218.12412131 | 845 | Sid, hardware fallback allowed | device only |
| droid-juicer | 0.4.3+bengalos1+nb20261218.12412131 | 845, 670, 7280 | Sid, hardware fallback allowed | device only |
| feedbackd | 0.8.11+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 0.8.11-1 |
| feedbackd-common | 0.8.11+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 0.8.11-1 |
| gir1.2-gdkpixbuf-2.0 | 2.44.8+dfsg-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 2.44.8+dfsg-1 |
| gstreamer1.0-libcamera | 0.8.0-4bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 0.8.0-4 |
| libcamera-ipa | 0.8.0-4bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 0.8.0-4 |
| libcamera0.8 | 0.8.0-4bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 0.8.0-4 |
| libfeedback-0.0-0 | 0.8.11+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 0.8.11-1 |
| libgdk-pixbuf-2.0-0 | 2.44.8+dfsg-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 2.44.8+dfsg-1 |
| libgdk-pixbuf2.0-bin | 2.44.8+dfsg-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 2.44.8+dfsg-1 |
| libgdk-pixbuf2.0-common | 2.44.8+dfsg-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 2.44.8+dfsg-1 |
| libgmobile-common | 0.7.5+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 0.7.5-1 |
| libgmobile0 | 0.7.5+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 0.7.5-1 |
| libnss-mymachines | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| libnss-systemd | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| libpam-systemd | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| libsystemd-shared | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| libsystemd0 | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| libudev1 | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| linux-image-7.2.0-next-20260820-sdm845+ | 7.2.0-bengalos.20261018 | 845 | Sid, hardware fallback allowed | device only |
| linux-image-7.2.14-sdm670+ | 7.2.14-bengalos.20261210 | 670 | Sid, hardware fallback allowed | device only |
| linux-image-7.2.8-sc7280+ | 7.2.8-bengalos.20261209 | 7280 | Sid, hardware fallback allowed | device only |
| systemd | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-boot | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-boot-efi | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-boot-tools | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-container | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-coredump | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-cryptsetup | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-homed | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-repart | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-resolved | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-sysv | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-timesyncd | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-tpm | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-ukify | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| systemd-userdbd | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |
| udev | 262.2-1bengalos1+nb20261218.12412131 | 845, 670, 7280, VM | Same binary from Sid | 263-1 |

The [first QEMU candidate](https://github.com/LiohMoeller/Tuxphone/actions/runs/50466249849)
reached package configuration before the debug-index policy failed. Its 22 systemd binaries
moved to 263-1. The following 12 binaries sort lower with dpkg --compare-versions,
despite the same upstream version: libgdk-pixbuf2.0-common, libgmobile-common, libfeedback-0.0-0, libgmobile0, libcamera0.8, gstreamer1.0-libcamera, libcamera-ipa, feedbackd-common, feedbackd, libgdk-pixbuf-2.0-0, gir1.2-gdkpixbuf-2.0, libgdk-pixbuf2.0-bin.
This is an intentional return to Debian packaging in **test** images only.
Only the initrd used plymouth-theme-phosh in these logs (now Debian 0.55.0-1). The spinner override stays.
For GdkPixbuf, feedbackd, gmobile and libcamera, test decoding, haptics, cutouts and cameras
on each board. Returning to the official revision may sort below a nightly of the same
upstream version. Review such cases against the installed baseline before promotion.

## Migration checks

Compare /usr/lib/tuxphone/packages.tsv with the previous image. The Sid match covers name,
version and architecture. It does not authenticate locally modified files. The existing
lockscreen adjustment, Discover filtering, device rules, firmware extraction, GPT label
shortening and sparse verification are separate from package selection.

Upgrade a copy of the last deployed image via its existing verified feed with disposable
test signing infrastructure established before the test. Never import a different production
trust root. Check free space and the actual old slot sizes, including 5 GiB layouts, first.
Keep all four transfer patterns. Record partition IDs, user records, encrypted home access and
a test file hash before and after update and rollback. Interrupt acquisition, reject corrupt
signatures and validate Vacuum, power loss and failed boot fallback. Check the original and
new slot can both unlock the same home. A same-build QEMU pair does not prove this transition.
Keep hardware and OTA approval separate.

## Device tests

The [ARM64 builds](https://github.com/LiohMoeller/Tuxphone/actions/runs/50467082284) also moved droid-juicer to Debian 0.4.3-1 (a thirteenth lower revision).
Each retained bengalos-base, bengalos-firmware-qcom, both Qualcomm support packages, the board kernel and its metapackage. The separate initrd uses bengalos-initramfs. Tuxupdate alpha13 does not implement user cache resume.

Leave TUXPHONE_SID_MIGRATION_VALIDATED unset until old-image upgrade, home unlock, rollback and hardware qualification are complete. Weekly builds continue without automatic promotion. Do not manually promote unqualified builds.

## Downstream differences (packaging/forky)

See the [package tracker](https://bengalos-team.pages.debian.net/bengalos-package-tracker/) and the [base package definitions](https://salsa.debian.org/BengalOS-team/pkgs/bengalos/-/blob/main/debian/control).

* [systemd 262.2 packaging](https://salsa.debian.org/BengalOS-team/pkgs/systemd/-/commit/860b8b39df052954ffcd4274ab17d1946424f212) enabled the upstream sysupdated interface. Sid 263-1 still required our matching-source interface build. [python3-pefile](https://salsa.debian.org/BengalOS-team/pkgs/systemd/-/commit/e64a9bfeddc4c5410513541091fce012cb8d9371) was a packaging build dependency. [Debian #1140568 workaround](https://salsa.debian.org/BengalOS-team/pkgs/systemd/-/commit/7b03133c43a35fb536f29600aad7db5cafe41920) suppressed tmpfiles errors during package installation. Neither adjustment was required to configure Sid here. Do not carry the suppression.
* [GdkPixbuf](https://salsa.debian.org/BengalOS-team/pkgs/gdk-pixbuf/-/commit/94eafe49801dae1fd9064d3e85538b2c62f117e3) avoided glycin for SVG for Phosh performance. Validate Plasma icons with Debian. [feedbackd](https://gitlab.freedesktop.org/feedbackd/feedbackd) and [gmobile](https://gitlab.gnome.org/World/Phosh/gmobile) were upstream nightlies selected by priority. Test haptics and cutout handling. An exact nightly delta is unverified.
* [Camera ISP sizing and quad Bayer](https://salsa.debian.org/BengalOS-team/pkgs/libcamera/-/commit/2f4a55d9644355784cbfb0c486130cbd8d908ef5) and [additional sensor profiles](https://salsa.debian.org/BengalOS-team/pkgs/libcamera/-/commit/02bd5e1f4dc46614a61bb2e201249c4329d736fa) were downstream additions. Require front and rear capture on each board, especially IMX519 and IMX376, before OTA. Restore only confirmed missing functionality.
* [Droid Juicer](https://salsa.debian.org/BengalOS-team/pkgs/droid-juicer/-/commit/c6c4cba97559b0f9566e19c74db8e289c172e25f) contains a Pixel 3 / 3 XL firmware change. Do not infer Pixel 3a coverage. Verify extraction, audio and modem on actual hardware.
* Base and initramfs packages supply files as well as dependencies. Qualcomm support covers UCM, firmware, remote processors and early userspace. Keep per-board kernels until equivalent DTBs, boot and devices are verified. The full downstream kernel series has not been independently reviewed.
