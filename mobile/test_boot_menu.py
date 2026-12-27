"""Fresh image boot-menu audit regression; the retired runtime migration is gone."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "audit_ssh", Path(__file__).resolve().parents[1] / "tools/audit-ssh.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class BootMenuImageAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.esp = Path(self.tmp.name) / "esp"
        self.path = self.esp / "loader/loader.conf"
        self.path.parent.mkdir(parents=True)
        self.usr = Path(self.tmp.name) / "usr"
        self.usr.mkdir()

    def test_fresh_five_seconds(self):
        self.path.write_bytes(b"# fresh image\ntimeout 5\n")
        audit.audit_boot_menu(self.esp)

    def test_wrong_missing_or_duplicate_timeout_fails(self):
        for data in (b"timeout 1\n", b"timeout 0\n", b"timeout 7\n",
                     b"# timeout 5\n", b"timeout 5\ntimeout 1\n",
                     b"  timeout 7\ntimeout 5\n", b""):
            with self.subTest(data=data):
                self.path.write_bytes(data)
                with self.assertRaisesRegex(ValueError, "Unexpected fresh ESP"):
                    audit.audit_boot_menu(self.esp)
        self.path.unlink()
        with self.assertRaisesRegex(ValueError, "Missing regular"):
            audit.audit_boot_menu(self.esp)

    def test_symlink_rejected(self):
        outside = self.esp / "other"
        outside.write_bytes(b"timeout 5\n")
        self.path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "Missing regular"):
            audit.audit_boot_menu(self.esp)

    def test_retired_migration_absent_and_reject_files_or_links(self):
        audit.audit_retired_boot_menu(self.usr)
        for name in ("lib/tuxphone/boot_menu.py",
                     "lib/systemd/system/tuxphone-boot-menu.service",
                     "lib/systemd/system/multi-user.target.d/90-tuxphone-boot-menu.conf"):
            path = self.usr / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("obsolete")
            with self.assertRaisesRegex(ValueError, "Retired boot menu"):
                audit.audit_retired_boot_menu(self.usr)
            path.unlink()
            path.symlink_to("missing-target")
            with self.assertRaisesRegex(ValueError, "Retired boot menu"):
                audit.audit_retired_boot_menu(self.usr)
            path.unlink()


if __name__ == "__main__":
    unittest.main()
