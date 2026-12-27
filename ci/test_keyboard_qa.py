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

    def test_real_nonprinting_wake_only_after_off_state(self):
        agent,qmp=Mock(),Mock()
        with patch.object(qemu,"mobile_dpms_mode",return_value="on"),patch.object(qemu,"call") as send:
            qemu.wake_keyboard_display(agent,qmp)
            send.assert_not_called()
        with patch.object(qemu,"mobile_dpms_mode",side_effect=["off","on"]),patch.object(qemu,"call") as send:
            qemu.wake_keyboard_display(agent,qmp)
            send.assert_called_once_with(qmp,"send-key",keys=[{"type":"qcode","data":"shift"}],**{"hold-time":70})

    def test_qa_idle_guard_is_released_even_on_failure(self):
        def guest(agent, script, timeout, output):
            output["out-data"] = ""
            return True
        with patch.object(qemu.socket,"socket"),patch.object(qemu,"guest_check",side_effect=guest) as mock:
            with self.assertRaisesRegex(RuntimeError,"real test failure"):
                with qemu.keyboard_idle_guard("/disposable/socket"):
                    raise RuntimeError("real test failure")
        commands=[c.args[1] for c in mock.call_args_list]
        self.assertTrue(any("systemd-inhibit --what=idle" in command for command in commands))
        self.assertIn("systemctl stop tuxphone-qa-keyboard-idle",commands[-1])


if __name__ == "__main__":
    unittest.main()
