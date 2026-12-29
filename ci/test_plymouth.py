"""Exercise exact old/current recipe theme normalization through the host CLI."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONFIG = "# Use bootsplash in initrd\n[Daemon]\nTheme={theme}\nShowDelay=0\nDeviceTimeout=8\nDeviceScale=1\n# Let power button act like escape\nXkbExtraEscButton=0x1008ff2a\n"


class PlymouthTests(unittest.TestCase):
    def test_previous_and_current_upstream_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            defaults = root / "plymouthd.defaults"
            config = root / "plymouthd.conf"
            for current in ("phosh", "bengalos", "spinner"):
                defaults.write_text(CONFIG.format(theme="phosh"))
                config.write_text(CONFIG.format(theme=current))
                subprocess.run([sys.executable, str(ROOT / "ci/normalize_plymouth.py"),
                                str(defaults), str(config)], check=True)
                for path in (defaults, config):
                    self.assertEqual(path.read_text(), CONFIG.format(theme="spinner"))

    def test_real_initrd_hook_checks_generated_frames(self):
        prepare = (ROOT / "prepare.sh").read_text()
        fragment = prepare[prepare.index("# Verify the actual final initramfs tree,"):
                           prepare.index('chmod 755 "$hook"', prepare.index("# Verify the actual final initramfs tree,")) + len('chmod 755 "$hook"')]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "mkosi.initrd.conf" / "mkosi.extra"
            frames = root / "usr/share/plymouth/themes/spinner"
            frames.mkdir(parents=True)
            for prefix, count in (("throbber", 30), ("animation", 36)):
                for i in range(1, count+1):
                    (frames / f"{prefix}-{i:04}.png").write_bytes(f"{prefix}-{i}".encode())
            config = root / "etc/plymouth/plymouthd.conf"
            config.parent.mkdir(parents=True)
            config.write_text(CONFIG.format(theme="spinner"))
            (frames / "spinner.plymouth").write_text("[Plymouth Theme]\nModuleName=two-step\n")
            subprocess.run(["bash", "-euc", fragment], cwd=tmp, check=True)
            hook = Path(tmp) / "mkosi.initrd.conf/mkosi.postinst.d/999-tuxphone-spinner.chroot"
            # Exercise the generated shell hook in a fixture root, not host /etc.
            script = hook.read_text().replace("/etc/plymouth/plymouthd.conf", str(config)).replace(
                "/usr/share/plymouth/themes/spinner/spinner.plymouth", str(frames / "spinner.plymouth")).replace(
                "cd /\n", f"cd {root}\n")
            def run():
                return subprocess.run(["sh", "-ec", script], capture_output=True)
            self.assertEqual(run().returncode, 0)
            config.write_text(CONFIG.format(theme="bengalos"))
            self.assertNotEqual(run().returncode, 0)
            config.write_text(CONFIG.format(theme="spinner"))
            (frames / "animation-0001.png").write_bytes(b"wrong")
            self.assertNotEqual(run().returncode, 0)

    def test_unknown_and_ambiguous_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            defaults = root / "plymouthd.defaults"
            config = root / "plymouthd.conf"
            for bad in (CONFIG.format(theme="ceratopsian"), CONFIG.format(theme="phosh") + "Theme=bengalos\n",
                        CONFIG.format(theme="phosh").replace("Theme=phosh\n", ""),
                        CONFIG.format(theme="phosh").replace("[Daemon]", "[Other]")):
                defaults.write_text(CONFIG.format(theme="phosh"))
                config.write_text(bad)
                result = subprocess.run([sys.executable, str(ROOT / "ci/normalize_plymouth.py"),
                                         str(defaults), str(config)], capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(config.read_text(), bad)


if __name__ == "__main__":
    unittest.main()
