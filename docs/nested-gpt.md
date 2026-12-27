# Nested GPT discovery

Preview 334 shipped Debian Sid systemd and udev 263-1. The actual signed ARM64
UKI initrd contained the upstream rule that accepts real block partitions
(and optical media), excludes loop devices from nested loop discovery, and
clears inherited nested-GPT flags on partitions before their own probe.
The earlier local 98-mark-subpartitions-workaround.rules added a broader
match. This has been removed from both the root and initrd staging trees.
The retained BengalOS `bengalos-hw-support-qcom-initramfs` package on
SDM670 and SC7280 also ships the rule (confirmed in 0.0.7+nb20261227.12491081).
The build-only postinstall hook runs in both the root and the initrd image,
verifies the upstream replacement, package ownership and the single exact
obsolete directive, then removes only this file. It does not remove any
other files from the hardware support package or change package selection.
An altered rule or changed upstream semantics stops the build.

The image audit verifies the upstream 99 and 60 rules and absence of the
old rule in mounted /usr and **all** CPIO archives in the actual UKI initrd,
including the raw CPIO appended after the Zstd frame. Unexpected layout or
different rule semantics fail closed before image release.

Native QEMU attaches a disposable synthetic 512-byte virtio disk with a
4096-byte nested userdata GPT and requires the actual upstream udev rule to
start systemd-loop and expose inner ESP/root partitions at 4096 bytes. The
normal blkid probe determines the sector size. Because this extra disk is not
the actual EFI boot disk, the test injects the boot-UUID-derived flag into
only the uniquely identified QA disk partition via a temporary /run rule.
It never changes a product rule, real device metadata or EFI variable.
The authentic EFI boot-UUID detection is confirmed on the physical phone,
not inferred from QEMU. Existing working public Preview 334 remains a
recovery option.
