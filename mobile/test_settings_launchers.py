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
    def test_canonical_static_hidden_preserves_every_other_byte(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apps = root / "system-applications"
            home = root / "user-applications"
            apps.mkdir()
            home.mkdir()
            untouched = {settings.MOBILE_ID: MOBILE, "kcm_users.desktop": KCM,
                         "kcm_tuxphone_profile.desktop": KCM, "my-copy.desktop": DESKTOP}
            desktop_ids = ["systemsettings.desktop", "kdesystemsettings.desktop"]
            for name, body in {**untouched, **dict.fromkeys(desktop_ids, DESKTOP)}.items():
                (apps / name).write_text(body)
            # A personal copy, even with the same canonical ID, is untouched.
            (home / desktop_ids[0]).write_text(DESKTOP)
            self.assertEqual(settings.install_hidden(apps), sorted(desktop_ids))
            expected = DESKTOP.replace("[Desktop Entry]\n", "[Desktop Entry]\nHidden=true\n", 1)
            for name in desktop_ids:
                self.assertEqual((apps / name).read_text(), expected)
            for name, body in untouched.items():
                self.assertEqual((apps / name).read_text(), body)
            self.assertEqual((home / desktop_ids[0]).read_text(), DESKTOP)
            self.assertEqual(settings.install_hidden(apps), sorted(desktop_ids))
            self.assertEqual((apps / desktop_ids[0]).read_text(), expected)

    def test_existing_flags_and_line_endings(self):
        original = DESKTOP.replace("NoDisplay=false", "NoDisplay=false\nHidden=false")
        self.assertEqual(settings.hidden(original), original.replace("Hidden=false","Hidden=true"))
        crlf = DESKTOP.replace("\n", "\r\n")
        self.assertEqual(settings.hidden(crlf), crlf.replace("[Desktop Entry]\r\n", "[Desktop Entry]\r\nHidden=true\r\n", 1))
        self.assertEqual(settings.hidden("[Desktop Entry]\nHidden=true\n"), "[Desktop Entry]\nHidden=true\n")
        with self.assertRaises(ValueError):
            settings.hidden("[Desktop Entry]\nType=Directory\n")

    def test_alias_within_exact_ids_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "systemsettings.desktop"
            source.write_text(DESKTOP)
            alias = root / "kdesystemsettings.desktop"
            alias.symlink_to(source.name)
            self.assertEqual(settings.install_hidden(root), [alias.name, source.name])
            self.assertEqual(settings.entry(source.read_text())["Hidden"], "true")
            self.assertTrue(alias.is_symlink())
            alias.unlink()
            mobile = root / settings.MOBILE_ID
            mobile.write_text(MOBILE)
            alias.symlink_to(mobile.name)
            with self.assertRaises(ValueError):
                settings.install_hidden(root)
            self.assertEqual(mobile.read_text(), MOBILE)

    def test_no_canonical_launcher_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / settings.MOBILE_ID).write_text(MOBILE)
            with self.assertRaises(ValueError):
                settings.install_hidden(root)


if __name__ == "__main__":
    unittest.main()
