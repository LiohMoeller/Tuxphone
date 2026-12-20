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


    def test_pinned_upstream_pattern_insertion(self):
        """Exercise the exact embedded transformer against the pinned recipe."""
        import subprocess
        import sys
        import tempfile

        body = CHANNEL.read_text().split("<<'PATTERN'\n", 1)[1].split("\nPATTERN", 1)[0]
        # Exact transfer file from pinned bengalos-recipes revision 151051e.
        upstream = "[Transfer]\nProtectVersion=%A\n\n[Source]\nType=url-file\n# sysupdate doesn't allow for per version folders :(\n# https://github.com/systemd/systemd/issues/41977\nPath=https://bengalos.phosh.mobi/images/roaming/%a/%W/\nMatchPattern=%M_@v.efi.xz\n\n[Target]\nType=regular-file\nPath=/EFI/Linux\nPathRelativeTo=boot\nMatchPattern=%M_@v_%a+@l.efi \\\n             %M_@v_%a.efi \\\n             %M_@v+@l-@d.efi \\\n             %M_@v+@l.efi \\\n             %M_@v.efi\nMode=0600\nTriesLeft=3\nTriesDone=0\nInstancesMax=2\n"
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "20-uki.transfer"
            path.write_text(upstream)
            result = subprocess.run([sys.executable, "-c", body, str(path)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            patched = path.read_text()
            self.assertIn("%M_@v_%a+@l-@d.efi", patched)
            self.assertEqual(patched.count("%M_@v_%a+@l-@d.efi"), 1)
            self.assertIn("%M_@v+@l-@d.efi", patched)
            self.assertLess(patched.index("%M_@v_%a+@l.efi"),
                            patched.index("%M_@v_%a+@l-@d.efi"))
            # Pinned template must not accidentally accept duplicate patterns.
            path.write_text(upstream.replace("%M_@v_%a.efi", "%M_@v_%a+@l.efi"))
            rejected = subprocess.run([sys.executable, "-c", body, str(path)],
                                      capture_output=True, text=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertEqual(path.read_text(), upstream.replace("%M_@v_%a.efi", "%M_@v_%a+@l.efi"))



if __name__ == "__main__":
    unittest.main()
