import tempfile
import unittest
from pathlib import Path
from hardware_versions import SOCS, add_platform, installed


class HardwareVersionTests(unittest.TestCase):
    def packages(self, soc):
        return {
            "bengalos-firmware-qcom": "1",
            "droid-juicer": "2",
            f"bengalos-kernel-{soc}": "3",
            f"linux-image-7.2.1-{soc}+": "4",
            "systemd": "5",
        }

    def test_actual_installed_versions_compare(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            expected = {}
            for soc in SOCS:
                pkgs = self.packages(soc)
                path = Path(tmp) / soc
                path.write_text("".join(f"{name} {version}\n" for name, version in pkgs.items()))
                paths.append(path)
                expected[soc] = {k: v for k, v in pkgs.items() if k != "systemd"}
            self.assertEqual(installed(paths), expected)
            path = paths[-1]
            path.write_text(path.read_text().replace("droid-juicer 2", "droid-juicer 3"))
            self.assertNotEqual(installed(paths), expected)

    def test_missing_or_ambiguous_kernel_never_produces_baseline(self):
        packages = self.packages("sc7280")
        del packages["linux-image-7.2.1-sc7280+"]
        with self.assertRaises(ValueError):
            add_platform(packages, "sc7280")
        packages["linux-image-7.2.1-sc7280+"] = "4"
        packages["linux-image-7.2.2-sc7280+"] = "6"
        with self.assertRaises(ValueError):
            add_platform(packages, "sc7280")

    def test_missing_hardware_package(self):
        packages = self.packages("sdm845")
        del packages["droid-juicer"]
        with self.assertRaises(KeyError):
            add_platform(packages, "sdm845")
