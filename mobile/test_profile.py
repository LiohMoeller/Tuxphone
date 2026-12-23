import json
import re
import unittest
import stat
import tempfile
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

import account
import avatars

ROOT = Path(__file__).resolve().parent


class ProfileTests(unittest.TestCase):
    def test_fresh_owner_is_fixed(self):
        self.assertEqual(account.create("anything", "12345678", "de_CH", "Name"), "name")

    def test_existing_owner_is_never_recreated_or_renamed(self):
        with patch.object(account, "OWNER") as owner:
            owner.exists.return_value = True
            self.assertEqual(account.create("user", "12345678", "de_CH", "Name"), "closed")

    def test_avatar_id_is_not_a_path(self):
        with patch.object(avatars, "catalogue", return_value={"pick": Path("/usr/share/plasma/avatars/a.png")}):
            self.assertIsNone(avatars.resolve_picture(""))
            self.assertEqual(avatars.resolve_picture("pick").name, "a.png")
            for value in (None, 1, False, "../../etc/shadow", "/etc/shadow", "unknown"):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    avatars.resolve_picture(value)

    def test_avatar_catalogue_rejects_symlinks_and_nonpictures(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root).resolve()
            (source / "real.png").write_bytes(b"picture")
            (source / "alias.png").symlink_to(source / "real.png")
            (source / "not-an-image.txt").write_text("x")
            with patch.object(avatars, "safe_file", return_value=True):
                pictures = avatars.catalogue([source])
                self.assertEqual(list(pictures.values()), [source / "real.png"])
                self.assertEqual(pictures, avatars.catalogue([source]))

    def test_avatar_must_be_a_public_root_owned_regular_file(self):
        info = SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_uid=0, st_size=100)
        self.assertTrue(avatars.safe_file(info))
        for changes in ({"st_uid":1000}, {"st_mode":stat.S_IFREG | 0o666},
                        {"st_mode":stat.S_IFLNK | 0o777}, {"st_mode":stat.S_IFREG | 0o600},
                        {"st_size":avatars.MAX_BYTES+1}, {"st_size":0}):
            self.assertFalse(avatars.safe_file(SimpleNamespace(**dict(vars(info), **changes))))

    def test_ui_does_not_request_unix_name(self):
        source = (ROOT / "Welcome.qml").read_text()
        self.assertNotIn("usernameStep", source)
        self.assertNotIn("suggestUsername", source)
        self.assertIn('user = "user"', source)
        self.assertIn("accountRealName", source)
        self.assertIn("accountAvatar", source)

    def test_native_mobile_only_kcm(self):
        folder = ROOT / "profile-kcm"
        meta = json.loads((folder / "kcm_tuxphone_profile.json").read_text())
        self.assertEqual(set(meta["KPlugin"]["FormFactors"]), {"phone", "handset"})
        cpp = (folder / "users.cpp").read_text()
        self.assertNotIn('"CreateHome"', cpp)
        self.assertNotIn('"RemoveHome"', cpp)
        self.assertIn('"ChangePasswordHome"', cpp)
        self.assertIn('json(passwordSecret(next))', cpp)
        self.assertIn('org.freedesktop.home1.HomeBusy', cpp)
        self.assertIn('is currently being executed', cpp)
        self.assertIn('result!=QStringLiteral("pending")', cpp)
        self.assertIn('remaining=30000-elapsed.elapsed()', cpp)
        self.assertIn('uid != getuid()', cpp)
        self.assertIn('user != ownerName()', cpp)
        self.assertIn('realName', cpp)
        ui = (folder / "ui/main.qml").read_text()
        self.assertNotIn("text: root.account ? root.account.name", ui)
        translations = set(re.findall(r'\btr\("([^"]+)"\)', ui))
        for lang in ("de", "fr", "it", "es", "nl", "pt_BR", "ja"):
            po = (folder / "po" / lang / "kcm_tuxphone_profile.po").read_text()
            self.assertFalse(translations - set(re.findall(r'^msgid "([^"]+)"', po, re.M)))


if __name__ == "__main__":
    unittest.main()
