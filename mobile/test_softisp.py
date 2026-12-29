import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

import softisp


class SoftIspTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.profile = Path(self.temp.name) / "device"
        self.profile.mkdir()
        self.root = self.profile / "mkosi.extra"
        self.dest = self.root / softisp.DESTINATION

    def stage(self, target):
        # The same host entry point that prepare.sh calls.
        subprocess.run(
            [sys.executable, str(Path(softisp.__file__)), "stage", target, str(self.profile)],
            check=True,
        )

    def fallback(self):
        self.dest.mkdir(parents=True)
        generic = self.dest / "uncalibrated.yaml"
        generic.write_text("version: 1\nalgorithms: []\n")
        return generic

    def test_originals_and_schema(self):
        directory = Path(softisp.__file__).with_name("softisp")
        self.assertEqual({p.name for p in directory.glob("*.yaml")}, set(softisp.DIGESTS))
        for name in softisp.DIGESTS:
            with self.subTest(name=name):
                raw = softisp.checked_bytes(directory / name)
                self.assertTrue(raw.startswith(b"# SPDX-License-Identifier: CC0-1.0\n"))
                data = yaml.safe_load(raw)
                self.assertEqual(data["version"], 1)
                algorithms = data["algorithms"]
                self.assertEqual([next(iter(a)) for a in algorithms],
                                 ["BlackLevel", "Awb", "Ccm", "Adjust", "Agc"])
                self.assertEqual(algorithms[0]["BlackLevel"]["blackLevel"], 4096)
                matrices = algorithms[2]["Ccm"]["ccms"]
                temperatures = [m["ct"] for m in matrices]
                self.assertEqual(temperatures, sorted(set(temperatures)))
                self.assertTrue(all(isinstance(ct, int) and ct > 0 for ct in temperatures))
                self.assertEqual(len(matrices), 4 if name == "imx355.yaml" else 6)
                for m in matrices:
                    self.assertEqual(len(m["ccm"]), 9)
                    self.assertTrue(all(math.isfinite(v) for v in m["ccm"]))

    def test_device_profile_installation(self):
        for target, names in softisp.PROFILES.items():
            with self.subTest(target=target):
                self.stage(target)
                hook = self.profile / softisp.HOOK
                self.assertEqual(hook.stat().st_mode & 0o777, 0o755)
                self.assertEqual(hook.read_bytes(), Path(softisp.__file__).read_bytes())
                staging = self.root / softisp.STAGING
                self.assertEqual({p.name for p in staging.iterdir()}, set(names))
                generic = self.fallback()
                original = generic.read_bytes()
                softisp.install_profiles(self.root)
                self.assertFalse(staging.exists())
                self.assertEqual(generic.read_bytes(), original)
                self.assertEqual({p.name for p in self.dest.iterdir()}, set(names) | {generic.name})
                for name in names:
                    self.assertEqual(softisp.checked_bytes(self.dest / name),
                                     softisp.checked_bytes(Path(softisp.__file__).with_name("softisp") / name))
                    self.assertEqual((self.dest / name).stat().st_mode & 0o777, 0o644)
                for p in self.dest.iterdir():
                    p.unlink()
                self.dest.rmdir()
                hook.unlink()

    def test_unrelated_profiles_unchanged(self):
        for target in ("qemu", "sc7280"):
            self.stage(target)
            self.assertEqual(list(self.profile.iterdir()), [])

    def test_keep_stock_profiles_and_symlinks(self):
        self.stage("sdm845")
        generic = self.fallback()
        stock = self.dest / "imx371.yaml"
        stock.write_bytes(b"future Debian profile\n")
        link = self.dest / "imx376.yaml"
        link.symlink_to("another-stock-profile.yaml")
        softisp.install_profiles(self.root)
        self.assertEqual(stock.read_bytes(), b"future Debian profile\n")
        self.assertTrue(link.is_symlink())
        self.assertEqual(str(link.readlink()), "another-stock-profile.yaml")
        self.assertEqual(generic.read_text(), "version: 1\nalgorithms: []\n")
        softisp.checked_bytes(self.dest / "imx519.yaml")

    def test_bad_staging_fails_before_installation(self):
        self.stage("sdm670")
        generic = self.fallback()
        (self.root / softisp.STAGING / "imx355.yaml").write_text("tampered")
        with self.assertRaises(ValueError):
            softisp.install_profiles(self.root)
        self.assertEqual(list(self.dest.iterdir()), [generic])

    def test_mkosi_renamed_postinstall_entry(self):
        self.stage("sdm845")
        generic = self.fallback()
        original = generic.read_bytes()
        hook = self.profile / softisp.HOOK
        # mkosi mounts each .chroot hook as /work/postinst, not its source name.
        postinst = self.profile / "work" / "postinst"
        postinst.parent.mkdir()
        postinst.write_bytes(hook.read_bytes())
        import runpy

        # Execute the actual staged script, renamed exactly as in mkosi.
        # Only the absolute chroot root and package query are fixture-specific.
        root = lambda path: self.root if path == "/" else Path(path)
        with patch.object(sys, "argv", [str(postinst), "final"]), \
                patch("pathlib.Path", side_effect=root), \
                patch("subprocess.check_output", return_value="installed") as dpkg:
            runpy.run_path(str(postinst), run_name="__main__")
            dpkg.assert_called_once_with(
                ["dpkg-query", "-W", "-f=${db:Status-Status}", "libcamera-ipa"],
                text=True,
            )
        self.assertEqual(generic.read_bytes(), original)
        self.assertFalse((self.root / softisp.STAGING).exists())
        for name in softisp.PROFILES["sdm845"]:
            softisp.checked_bytes(self.dest / name)
        with patch.object(sys, "argv", [str(postinst), "unexpected"]), \
                patch("subprocess.check_output") as dpkg:
            with self.assertRaises(SystemExit):
                runpy.run_path(str(postinst), run_name="__main__")
            dpkg.assert_not_called()

    def test_missing_fallback_fails(self):
        self.stage("sdm670")
        with self.assertRaises(ValueError):
            softisp.install_profiles(self.root)
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
