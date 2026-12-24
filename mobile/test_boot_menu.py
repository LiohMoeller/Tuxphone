import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import boot_menu


class BootMenuMigration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.esp = self.root / "esp"
        self.path = self.esp / "loader" / "loader.conf"
        self.path.parent.mkdir(parents=True)
        self.stamp = self.root / "state" / "boot-menu-default-v1"

    def test_old_default_and_once_only(self):
        self.path.write_bytes(boot_menu.OLD)
        self.assertEqual(boot_menu.migrate(self.esp, self.stamp), "old shipped default migrated to five seconds")
        self.assertEqual(self.path.read_bytes(), boot_menu.NEW)
        self.assertTrue(self.stamp.is_file())
        # A later preference is not silently overridden.
        self.path.write_bytes(boot_menu.OLD)
        self.assertEqual(boot_menu.migrate(self.esp, self.stamp), "already checked")
        self.assertEqual(self.path.read_bytes(), boot_menu.OLD)

    def test_custom_config(self):
        for value in (b"timeout 1\neditor no\n", b"timeout 0\n", b"timeout 7\n", boot_menu.NEW):
            self.path.write_bytes(value)
            self.stamp.unlink(missing_ok=True)
            boot_menu.migrate(self.esp, self.stamp)
            self.assertEqual(self.path.read_bytes(), value)

    def test_automount_and_real_vfat_are_both_listed(self):
        autofs = "/boot autofs rw,relatime,timeout=120 0:42"
        fat = "/boot vfat rw,nosuid,nodev,noexec,nosymfollow 254:1"
        self.assertTrue(boot_menu.writable_esp_mount(autofs+"\n"+fat, "254:1"))
        self.assertTrue(boot_menu.writable_esp_mount(fat+"\n"+autofs, "254:1"))
        self.assertTrue(boot_menu.writable_esp_mount(fat, "254:1"))
        self.assertFalse(boot_menu.writable_esp_mount(autofs, "0:42"))
        self.assertFalse(boot_menu.writable_esp_mount(autofs+"\n"+fat, "0:42"))
        self.assertFalse(boot_menu.writable_esp_mount(fat.replace("rw,", "ro,"), "254:1"))
        self.assertFalse(boot_menu.writable_esp_mount(fat.replace("vfat", "ext4"), "254:1"))
        self.assertFalse(boot_menu.writable_esp_mount(fat.replace("/boot", "/other"), "254:1"))
        self.assertFalse(boot_menu.writable_esp_mount(fat+"\n"+fat, "254:1"))

    def test_missing_configuration_retries(self):
        with self.assertRaises(FileNotFoundError):
            boot_menu.migrate(self.esp, self.stamp)
        self.assertFalse(self.stamp.exists())

    def test_symlink_rejected(self):
        outside = self.root / "outside"
        outside.write_bytes(boot_menu.OLD)
        self.path.symlink_to(outside)
        with self.assertRaises(RuntimeError):
            boot_menu.migrate(self.esp, self.stamp)
        self.assertEqual(outside.read_bytes(), boot_menu.OLD)
        self.assertFalse(self.stamp.exists())

    def test_failed_replace_keeps_original(self):
        self.path.write_bytes(boot_menu.OLD)
        with patch.object(boot_menu.os, "replace", side_effect=OSError("failure")):
            with self.assertRaises(OSError):
                boot_menu.migrate(self.esp, self.stamp)
        self.assertEqual(self.path.read_bytes(), boot_menu.OLD)
        self.assertFalse(self.stamp.exists())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])


if __name__ == "__main__":
    unittest.main()
