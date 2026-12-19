import os
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("firmware-path-compat")


class FirmwarePathCompatTests(unittest.TestCase):
    def test_legacy_firmware_gets_upstream_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "var/lib/firmware"
            (root / "qcom/sdm845/oneplus6").mkdir(parents=True)
            (root / "qcom/sdm845/oneplus6/adsp.mbn").write_text("fixture")
            (root / "qca/oneplus6").mkdir(parents=True)
            (root / "qca/oneplus6/crnv21.bin").write_text("fixture")

            subprocess.run(["sh", str(SCRIPT), str(root)], check=True)

            self.assertTrue((root / "qcom/sdm845/OnePlus/enchilada/adsp.mbn").is_file())
            self.assertTrue((root / "qca/OnePlus/enchilada/crnv21.bin").is_file())
            self.assertEqual(
                os.readlink(root / "qcom/sdm845/OnePlus/enchilada"),
                "../oneplus6",
            )

    def test_upstream_firmware_gets_legacy_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "usr/lib/firmware"
            (root / "qcom/sdm845/OnePlus/enchilada").mkdir(parents=True)
            (root / "qcom/sdm845/OnePlus/enchilada/adsp.mbn").write_text("fixture")
            (root / "qca/OnePlus/enchilada").mkdir(parents=True)
            (root / "qca/OnePlus/enchilada/crnv21.bin").write_text("fixture")

            subprocess.run(["sh", str(SCRIPT), str(root)], check=True)

            self.assertTrue((root / "qcom/sdm845/oneplus6/adsp.mbn").is_file())
            self.assertTrue((root / "qca/oneplus6/crnv21.bin").is_file())

    def test_missing_firmware_does_not_create_dangling_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "firmware"
            root.mkdir()
            subprocess.run(["sh", str(SCRIPT), str(root)], check=True)
            self.assertFalse((root / "qcom/sdm845/OnePlus/enchilada").exists())
            self.assertFalse((root / "qca/OnePlus/enchilada").exists())


if __name__ == "__main__":
    unittest.main()
