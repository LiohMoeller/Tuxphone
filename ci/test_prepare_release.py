"""Exercise release preparation with local files, without a token or GitHub."""
import hashlib
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PHONES = (("sdm845", "phone-test", "OnePlus6", ""),
          ("sdm670", "pixel-test", "Pixel3a", "Pixel3a-"),
          ("sc7280", "sc7280-test", "SC7280", "SC7280-"))


class PrepareRelease(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "qemu").mkdir()
        (self.root / "qemu/download.sh").write_text("demo")
        self.inputs = {}
        for soc, *_ in PHONES:
            self.add(soc, f"Tuxphone-Plasma-{soc}-OTA-flash", ["Tuxphone_20261217000000.img.xz"])
        self.add("vm", "Tuxphone-qemu-arm64", ["Tuxphone-qemu-arm64.qcow2", "version.txt", "start.sh"])

    def add(self, key, name, files):
        folder = self.root / "release-inputs" / name
        folder.mkdir(parents=True)
        manifest = []
        for file in files:
            (folder / file).write_text(key)
            manifest.append(f"{hashlib.sha256(key.encode()).hexdigest()}  {file}\n")
        (folder / "SHA256SUMS").write_text("".join(manifest))
        self.inputs[key] = folder / files[0]

    def prepare(self):
        return subprocess.run(["bash", ROOT / "ci/prepare-release.sh"], cwd=self.root,
                              capture_output=True, text=True)

    def test_client_filenames_and_digests(self):
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        for soc, directory, model, prefix in PHONES:
            folder = self.root / directory
            filename = f"Tuxphone-{model}.img.xz"
            part = (folder / (prefix + "parts.txt")).read_text().strip()
            self.assertEqual(part, filename + ".part-00")
            self.assertEqual((folder / part).read_text(), soc)
            self.assertEqual((folder / (prefix + "SHA256SUMS")).read_text(),
                             f"{hashlib.sha256(soc.encode()).hexdigest()}  {filename}\n")
        tar = (self.root / "qemu-parts.txt").read_text().strip()
        self.assertEqual(tar, "Tuxphone-qemu-arm64.tar.part-00")
        digest = hashlib.sha256((self.root / tar).read_bytes()).hexdigest()
        self.assertEqual((self.root / "qemu-archive.sha256").read_text(),
                         f"{digest}  Tuxphone-qemu-arm64.tar\n")
        with tarfile.open(self.root / tar) as archive:
            files = ["Tuxphone-qemu-arm64.qcow2", "start.sh", "version.txt", "SHA256SUMS"]
            self.assertEqual(archive.getnames(), files)
            for name in files:
                original = self.inputs["vm"].parent / name
                self.assertEqual(archive.extractfile(name).read(), original.read_bytes())

    def test_first_worker_error_blocks_release(self):
        self.inputs["sdm845"].write_text("corrupt")
        self.assertNotEqual(self.prepare().returncode, 0)

    def test_missing_qemu_blocks_release(self):
        self.inputs["vm"].unlink()
        self.assertNotEqual(self.prepare().returncode, 0)
