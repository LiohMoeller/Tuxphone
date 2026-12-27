# Boot menu default and retirement of one-time migration

Fresh phone images have a five-second systemd-boot menu timeout. The pinned
BengalOS ESP template is changed in prepare.sh, and the actual FAT ESP is now
audited before the image can be published. Native QEMU verifies the fresh boot.

The historical one-time service migrated the exact original one-second ESP
configuration. Preview 286 (23 December) first had the five-second fresh
default; the migration's actual VFAT/automount handling was refined afterward.
The approved freshly flashed Btrfs Preview 334 already has five seconds.
The migration service and its installed hook are now retired.
No existing loader configuration, EFI variable, old migration stamp or
personal data is removed or rewritten by this retirement.

OTA replaces the signed system partitions and UKI, not loader.conf. An
installation that skipped all migration-bearing releases and still has the old
one-second timeout may therefore retain that timeout. An existing custom
timeout is preserved as well. No OTA needs to be blocked and no reflash is
required solely for this change. A new installation is recommended when someone
wants the new encrypted Btrfs home; that is a separate, destructive installation
operation rather than an automatic OTA conversion.

The signed OTA QEMU test preserves a custom ESP configuration byte for byte
and a historical marker, and verifies the retired unit is absent. This change
does not address U-Boot, firmware graphics/font sizing or warm-reboot behavior.
