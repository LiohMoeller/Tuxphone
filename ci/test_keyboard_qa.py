"""Keep native keyboard foreground recovery bounded and independent of input assertions."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("qemu", Path(__file__).resolve().parents[1] / "qemu/test.py")
qemu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qemu)


class KeyboardForegroundTests(unittest.TestCase):
    def test_visible_probe_does_not_need_activation(self):
        activate = Mock()
        with patch.object(qemu, 'wait_for') as wait:
            qemu.wait_keyboard_probe_foreground(Mock(), activate)
        activate.assert_not_called()
        self.assertEqual(wait.call_count, 1)

    def test_recover_actual_visibility_after_focus_race(self):
        activate = Mock()
        visible = Mock()
        with patch.object(qemu, 'wait_for', side_effect=[SystemExit("hidden"), None]) as wait:
            qemu.wait_keyboard_probe_foreground(visible, activate)
        activate.assert_called_once()
        self.assertEqual([c.args[0] for c in wait.call_args_list], [visible, visible])

    def test_missing_visible_frame_cannot_pass(self):
        activate = Mock()
        with patch.object(qemu, 'wait_for', side_effect=SystemExit("hidden")):
            with self.assertRaisesRegex(SystemExit, "did not become visible"):
                qemu.wait_keyboard_probe_foreground(Mock(), activate)
        self.assertEqual(activate.call_count, 2)

    def test_activation_failure_cannot_pass(self):
        with patch.object(qemu, 'wait_for', side_effect=SystemExit("hidden")):
            with self.assertRaisesRegex(SystemExit, "activation failed"):
                qemu.wait_keyboard_probe_foreground(Mock(), Mock(side_effect=SystemExit("activation failed")))


if __name__ == "__main__":
    unittest.main()
