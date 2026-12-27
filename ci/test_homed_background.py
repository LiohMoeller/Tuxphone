"""Test the native home reserve QA probe without manipulating real filesystems."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock


SOURCE = Path(__file__).resolve().parents[1] / "tests" / "home-storage.py"
NAMES = {"storage_sample", "wait_native_rebalance"}
MODULE = ast.parse(SOURCE.read_text())
FUNCTIONS = [node for node in MODULE.body if isinstance(node, ast.FunctionDef) and node.name in NAMES]
assert len(FUNCTIONS) == len(NAMES)
PROBE = compile(ast.Module(FUNCTIONS, type_ignores=[]), str(SOURCE), "exec")
GIB = 1024**3


class NativeRebalanceGateTests(unittest.TestCase):
    def fixture(self, samples, times, mounted=True):
        os = Mock()
        os.path.ismount.return_value = mounted
        os.statvfs.side_effect = [
            SimpleNamespace(f_bavail=free, f_frsize=1)
            for sample in samples for free in sample
        ]
        time = Mock()
        time.monotonic.side_effect = times
        image = Mock()
        image.stat.return_value = SimpleNamespace(st_size=93 * GIB, st_blocks=93 * GIB // 512)
        namespace = dict(os=os, time=time, home=Mock(), image=image,
                         phase="initial", print=Mock())
        exec(PROBE, namespace)
        return namespace

    def test_wait_for_stable_real_reserve(self):
        n = self.fixture([(864 * 1024, 92 * GIB), (15 * GIB, 77 * GIB),
                          (15 * GIB, 77 * GIB)], [0, 0, 30])
        n["wait_native_rebalance"]()
        self.assertEqual(n["time"].sleep.call_count, 2)
        n["print"].assert_any_call("QA_HOMED_BACKGROUND_RESERVE", "initial", flush=True)

    def test_full_backing_cannot_pass(self):
        n = self.fixture([(864 * 1024, 92 * GIB)], [0, 16 * 60])
        with self.assertRaisesRegex(AssertionError, "did not restore"):
            n["wait_native_rebalance"]()

    def test_one_successful_sample_is_not_enough(self):
        n = self.fixture([(15 * GIB, 77 * GIB), (864 * 1024, 92 * GIB)],
                         [0, 0, 16 * 60])
        with self.assertRaisesRegex(AssertionError, "did not restore"):
            n["wait_native_rebalance"]()

    def test_unmounted_home_cannot_pass(self):
        n = self.fixture([], [0], mounted=False)
        with self.assertRaisesRegex(AssertionError, "disappeared"):
            n["wait_native_rebalance"]()

    def test_genuinely_full_inner_home_cannot_pass(self):
        n = self.fixture([(15 * GIB, 0)], [0, 16 * 60])
        with self.assertRaisesRegex(AssertionError, "did not restore"):
            n["wait_native_rebalance"]()


if __name__ == "__main__":
    unittest.main()
