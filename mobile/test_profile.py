import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

import account

ROOT = Path(__file__).resolve().parent


class ProfileTests(unittest.TestCase):
    def test_fresh_owner_is_fixed(self):
        self.assertEqual(account.create("anything", "12345678", "de_CH", "Name"), "name")

    def test_existing_owner_is_never_recreated_or_renamed(self):
        with patch.object(account, "OWNER") as owner:
            owner.exists.return_value = True
            self.assertEqual(account.create("user", "12345678", "de_CH", "Name"), "closed")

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
