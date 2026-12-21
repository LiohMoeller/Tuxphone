"""Regression coverage for Debian Sid immutable Qualcomm UKI kernel policy."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
from normalize_kernel_policy import normalize, WEAK, STRONG

QCOM = "[Content]\nKernelCommandLine=\n" + WEAK + "\n        firmware_class.path=/var/lib/firmware/\n"
IMMUTABLE = "[Content]\nKernelCommandLine=\n" + STRONG + "\n        usrhash=\n"

class KernelPolicyTests(unittest.TestCase):
    def test_signed_policy_retained_and_ota_slot_discovery_preserved(self):
        q, i = normalize(QCOM, IMMUTABLE)
        self.assertNotIn(WEAK, q)
        self.assertIn("firmware_class.path=", q)
        self.assertEqual(i.count(STRONG), 1)
        self.assertEqual(i, IMMUTABLE)

    def test_preserve_version_filter_and_signed_discovery(self):
        profile = IMMUTABLE + "        systemd.image_filter=usr=tp-%v:usr-verity=tp-%v-v:usr-verity-sig=tp-%v-vs\n"
        _, result = normalize(QCOM, profile)
        self.assertEqual(result, profile)
        self.assertEqual(result.count("usrhash="), 1)

    def test_reject_changed_upstream_policy(self):
        with self.assertRaises(ValueError):
            normalize(QCOM.replace(WEAK, "        systemd.image_policy=usr=signed"), IMMUTABLE)

    def test_reject_missing_strict_policy(self):
        with self.assertRaises(ValueError):
            normalize(QCOM, IMMUTABLE.replace(STRONG, ""))

    def test_reject_changed_usrhash_generation(self):
        with self.assertRaises(ValueError):
            normalize(QCOM, IMMUTABLE.replace("        usrhash=\n", ""))

    def test_reject_double_strict_policy(self):
        with self.assertRaises(ValueError):
            normalize(QCOM, IMMUTABLE + STRONG + "\n")

if __name__ == "__main__":
    unittest.main()
