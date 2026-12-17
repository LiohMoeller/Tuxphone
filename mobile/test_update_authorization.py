import unittest
from update_authorization import allowed

class TestUpdateAuthorization(unittest.TestCase):
    def test_forward_version_only(self):
        installed = 'ID=tuxphone\nIMAGE_VERSION="20261216211315"\n'
        self.assertTrue(allowed("20261216211316", installed))
        for candidate in ("20261216211315", "20261216211314", "", "latest", "123", "20261216211316;id"):
            self.assertFalse(allowed(candidate, installed))
    def test_missing_invalid_duplicate_installed_version(self):
        for content in ("", "VERSION_ID=20261216211315", "IMAGE_VERSION=unknown",
                        "IMAGE_VERSION=20261216211315\nIMAGE_VERSION=20261216211314"):
            self.assertFalse(allowed("20261216211316", content))

if __name__ == "__main__":
    unittest.main()
