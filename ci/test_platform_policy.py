"""Regression: prepare must keep the selected SoC across recipe enumeration."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PREPARE = (ROOT / "prepare.sh").read_text()


class PlatformPolicy(unittest.TestCase):
    def test_target_and_exceptions(self):
        # Run the actual preparation fragments, without cloning recipes or building images.
        select = PREPARE[PREPARE.index("readonly target_soc="):PREPARE.index("\npin=")]
        loop = PREPARE[PREPARE.index("while IFS="):PREPARE.index("\ncurl -fsSL")]
        pins = PREPARE[PREPARE.index('case "$target_soc" in\n  sdm845)'):PREPARE.index("\nmkdir -p mkosi.extra/usr")]
        audit = PREPARE[PREPARE.index("# Audit only the exceptions"):PREPARE.index('\ninstall -Dm755 "$mobile/check-hardware.chroot"')]
        expected = {
            "qemu": {"tuxupdate"},
            "sdm845": {"tuxupdate", "droid-juicer", "bengalos-firmware-qcom"},
            "sdm670": {"tuxupdate", "bengalos-firmware-qcom", "bengalos-kernel-sdm670", "linux-image-*-sdm670+"},
            "sc7280": {"tuxupdate", "bengalos-firmware-qcom", "bengalos-kernel-sc7280", "linux-image-*-sc7280+"},
        }
        for target, packages in expected.items():
            with self.subTest(target=target), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                cwd = root / "work/base"
                cwd.mkdir(parents=True)
                # Include multiple SC7280 boards and exercise the EOF read.
                rows = [("sdm845", "enchilada"), ("sdm670", "sargo"), ("sc7280", "fp5"), ("sc7280", "otter")]
                (root / "devices.tsv").write_text("".join(f"{soc}\t{board}\t{board}\n" for soc, board in rows))
                for soc, id in rows:
                    p = cwd / f"mkosi.conf.d/mkosi.profiles/device-{soc}/mkosi.conf"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.touch()
                    p = cwd / f"docs/devices/{soc}.md"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    with p.open("a") as out:
                        out.write(f"({id})\n")
                (cwd / "prefs").mkdir()
                (cwd / "mkosi.extra/usr/lib/tuxphone").mkdir(parents=True)
                script = "\n".join(("set -eu", select, loop, "prefs=prefs", pins, audit))
                env = {"mobile": str(ROOT / "mobile")}
                subprocess.run(["bash", "-c", script, "_", target], cwd=cwd,
                               env={**os.environ, **env}, check=True)
                policy = cwd / "mkosi.extra/usr/lib/tuxphone"
                self.assertEqual((policy / "target-soc").read_text().strip(), target)
                allowed = set()
                for line in (policy / "package-exceptions").read_text().splitlines():
                    if line and not line.startswith("#"):
                        allowed.update(line.split("|")[0].split())
                self.assertEqual(allowed, packages)
                preferred = [line[9:].split() for line in (cwd / "prefs/tuxphone").read_text().splitlines()
                             if line.startswith("Package: ") and line != "Package: *"]
                self.assertEqual(set(sum(preferred, [])), packages - {"tuxupdate"})


if __name__ == "__main__":
    unittest.main()
