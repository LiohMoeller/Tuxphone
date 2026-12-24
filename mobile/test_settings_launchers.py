import tempfile
from pathlib import Path
import unittest
import settings_launchers as settings

DESKTOP = """[Desktop Entry]
Type=Application
Name=System Settings
Name[de]=Systemeinstellungen
Exec=systemsettings %u
Icon=preferences-system
NoDisplay=false

[Desktop Action Example]
Name=Action
Exec=systemsettings kcm_users
"""
MOBILE = DESKTOP.replace("Exec=systemsettings %u", "Exec=plasma-settings")
KCM = DESKTOP.replace("Exec=systemsettings %u", "Exec=systemsettings kcm_users")


class SettingsLauncherTests(unittest.TestCase):
    def test_only_desktop_app_not_other_kcms(self):
        self.assertTrue(settings.is_desktop_launcher("systemsettings.desktop", DESKTOP))
        self.assertTrue(settings.is_desktop_launcher("kdesystemsettings.desktop", DESKTOP))
        self.assertTrue(settings.is_desktop_launcher("old-copy.desktop", DESKTOP))
        self.assertFalse(settings.is_desktop_launcher(settings.MOBILE_ID, MOBILE))
        self.assertFalse(settings.is_desktop_launcher("kcm_users.desktop", KCM))
        self.assertFalse(settings.is_desktop_launcher("kcm_tuxphone_backup.desktop", KCM))
        self.assertFalse(settings.is_desktop_launcher("other.desktop", MOBILE + "\nTryExec=systemsettings"))

    def test_valid_complete_overrides_keep_originals(self):
        with tempfile.TemporaryDirectory() as temp:
            source, destination = Path(temp) / "source", Path(temp) / "override"
            source.mkdir()
            for name, body in (("systemsettings.desktop", DESKTOP), ("kdesystemsettings.desktop", DESKTOP),
                               (settings.MOBILE_ID, MOBILE), ("kcm_users.desktop", KCM),
                               ("kcm_tuxphone_profile.desktop", KCM)):
                (source / name).write_text(body)
            self.assertEqual(settings.install_overrides(source, destination),
                             ["kdesystemsettings.desktop", "systemsettings.desktop"])
            for path in destination.iterdir():
                data = path.read_text()
                self.assertEqual(settings.entry(data)["NoDisplay"], "true")
                self.assertNotEqual(settings.entry(data).get("Hidden"), "true")
                self.assertIn("Name[de]=Systemeinstellungen", data)
                self.assertIn("[Desktop Action Example]", data)
                self.assertIn("Exec=systemsettings kcm_users", data)
                self.assertEqual((source / path.name).read_text(), DESKTOP)

    def test_old_user_override_preserves_metadata_and_other_apps(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            path = data / "systemsettings.desktop"
            other = data / "kcm_tuxphone_backup.desktop"
            path.write_text(DESKTOP)
            other.write_text(KCM)
            self.assertTrue(settings.migrate_user_overrides(data))
            self.assertEqual(path.read_text(), DESKTOP.replace("NoDisplay=false", "NoDisplay=true"))
            self.assertEqual(other.read_text(), KCM)
            self.assertFalse(settings.migrate_user_overrides(data))

    def test_existing_symlink_target_is_never_modified(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.desktop"
            source.write_text(DESKTOP)
            apps = root / "applications"
            apps.mkdir()
            path = apps / "systemsettings.desktop"
            path.symlink_to(source)
            self.assertTrue(settings.migrate_user_overrides(apps))
            self.assertFalse(path.is_symlink())
            self.assertTrue(path.with_name(path.name + ".tuxphone-original").is_symlink())
            self.assertEqual(source.read_text(), DESKTOP)
            self.assertEqual(settings.entry(path.read_text())["NoDisplay"], "true")

    def test_valid_override_not_hidden_tombstone(self):
        data = settings.no_display(DESKTOP.replace("NoDisplay=false", "Hidden=true"), valid_override=True)
        fields = settings.entry(data)
        self.assertEqual(fields["NoDisplay"], "true")
        self.assertEqual(fields["Hidden"], "false")
        self.assertEqual(fields["Exec"], "systemsettings %u")


if __name__ == "__main__":
    unittest.main()
