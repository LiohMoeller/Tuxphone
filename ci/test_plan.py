import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from plan import classify, fingerprint


class PlanTests(unittest.TestCase):
    def test_documentation_only(self):
        self.assertEqual(classify(["README.md", "docs/guide.md"]), "docs")

    def test_qemu_only(self):
        self.assertEqual(classify(["qemu/test.py", "tests/greeter.py", "mobile/test_flathub.py"]), "qemu")

    def test_qemu_build_only(self):
        self.assertEqual(classify(["qemu/build.sh", "qemu/test.py"]), "qemu")

    def test_device_specific_checks(self):
        self.assertEqual(classify(["tools/check-sargo.py"]), "sdm670")
        self.assertEqual(classify(["tools/check-enchilada.sh"]), "sdm845-sc7280")

    def test_system_wins(self):
        self.assertEqual(classify(["qemu/test.py", "mobile/flathub.py"]), "full")

    def test_unknown_changes_fail_closed(self):
        for path in ["new-file", "ota/load.sh", "ci/plan.py", ".github/workflows/qemu.yml"]:
            self.assertEqual(classify([path]), "full")
        self.assertEqual(classify([]), "full")

    def test_exact_artifact_fingerprint(self):
        old = Path.cwd()
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                def git(*args):
                    subprocess.run(["git", *args], check=True, capture_output=True)
                git("init", "-q")
                git("config", "user.name", "CI")
                git("config", "user.email", "ci@example.invalid")
                Path("qemu").mkdir()
                Path("qemu/build.sh").write_text("original")
                Path("qemu/test.py").write_text("original")
                git("add", ".")
                git("commit", "-qm", "base")
                first = fingerprint("HEAD", "a" * 40, "preview")
                Path("qemu/test.py").write_text("new test")
                git("commit", "-qam", "test-only")
                self.assertEqual(first, fingerprint("HEAD", "a" * 40, "preview"))
                self.assertNotEqual(first, fingerprint("HEAD", "a" * 40, "ota"))
                self.assertNotEqual(first, fingerprint("HEAD", "b" * 40, "preview"))
                Path("qemu/build.sh").write_text("changed")
                git("commit", "-qam", "system")
                self.assertNotEqual(first, fingerprint("HEAD", "a" * 40, "preview"))
            finally:
                os.chdir(old)


if __name__ == "__main__":
    unittest.main()
