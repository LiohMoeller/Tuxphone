"""Guard systemd-sysupdate UKI recognition after systemd-boot renames attempt counters."""
from pathlib import Path
import re
import unittest

CHANNEL = Path(__file__).resolve().parents[1] / "channel.sh"


def matches(pattern, filename):
    expr = re.escape(pattern)
    expr = expr.replace("@v", r"(?P<version>[0-9]{14})")
    expr = expr.replace("@l", r"[0-9]+")
    expr = expr.replace("@d", r"[0-9]+")
    return bool(re.fullmatch(expr, filename))


class UKIBootAssessmentPatterns(unittest.TestCase):
    def test_transfer_writes_architecture_aware_both_counters(self):
        source = CHANNEL.read_text()
        self.assertIn("20-uki", source)
        self.assertIn("%M_@v_%a+@l-@d.efi", source)
        self.assertIn("Unexpected upstream UKI boot-assessment patterns", source)

    def test_post_boot_name_matches_after_successful_attempt(self):
        version = "20261220160031"
        prefix = f"Tuxphone_{version}_arm64"
        self.assertTrue(matches("Tuxphone_@v_arm64+@l-@d.efi", prefix + "+2-1.efi"))
        self.assertTrue(matches("Tuxphone_@v_arm64+@l.efi", prefix + "+3.efi"))
        self.assertTrue(matches("Tuxphone_@v_arm64.efi", prefix + ".efi"))
        self.assertFalse(matches("Tuxphone_@v_arm64+@l.efi", prefix + "+2-1.efi"))

    def test_no_other_version_recognized(self):
        self.assertFalse(matches("Tuxphone_@v_arm64+@l-@d.efi",
                                 "Tuxphone_invalid_arm64+2-1.efi"))


if __name__ == "__main__":
    unittest.main()
