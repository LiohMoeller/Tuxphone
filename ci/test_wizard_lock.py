"""Reject the lock-screen wallpaper as false wizard evidence; authenticate QA only."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("qemu_checks", Path(__file__).resolve().parents[1] / "qemu/test.py")
qemu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qemu)


def frame(width, height, wizard):
    # Synthetic neutral-colour landmarks with the same proportions observed
    # in real fresh/legacy welcome and failed lock-screen screenshots. No
    # artwork, credentials or captured user data is stored in the fixture.
    pixels = bytearray(bytes((40, 70, 90)) * width * height)
    def box(x1, y1, x2, y2):
        for y in range(int(y1*height), int(y2*height)):
            for x in range(int(x1*width), int(x2*width)):
                i = (y*width+x)*3
                pixels[i:i+3] = b"\xf4\xf4\xf4"
    if wizard:
        box(.39, .49, .61, .50)
        box(.42, .51, .58, .52)
        box(.91, .967, .94, .975)
        box(.44, .95, .56, .955)
    else:
        box(.35, .07, .65, .11)
    return width, height, bytes(pixels)


class WizardLockTests(unittest.TestCase):
    def test_positive_welcome_and_negative_lock_at_proportional_sizes(self):
        for width, height in ((720,1280), (360,640), (1080,1920)):
            with self.subTest(width=width):
                self.assertTrue(qemu.wizard_welcome_frame(*frame(width,height,True)))
                self.assertFalse(qemu.wizard_welcome_frame(*frame(width,height,False)))
        self.assertFalse(qemu.wizard_welcome_frame(720,1280,b""))

    def test_native_state_errors_never_mean_unlocked(self):
        for ok, value, want in ((True,"b true",True),(True,"b false",False),
                                (False,"b false",None),(True,"unexpected",None)):
            def guest(agent, query, **kwargs):
                self.assertIn("org.freedesktop.ScreenSaver GetActive", query)
                kwargs["output"]["out-data"] = value
                return ok
            with patch.object(qemu,"guest_check",side_effect=guest):
                self.assertIs(qemu.native_screen_locked(Mock()), want)

    def run_unlock(self, states, succeeds=True):
        with patch.object(qemu.socket,"socket"),patch.object(qemu,"qmp_connection"), \
                patch.object(qemu,"native_screen_locked",side_effect=states), \
                patch.object(qemu,"wake_keyboard_display") as wake,patch.object(qemu,"swipe") as swipe, \
                patch.object(qemu,"call") as key,patch.object(qemu.time,"sleep"), \
                patch.object(qemu,"wait_for",side_effect=lambda check,message,duration: check() or (_ for _ in ()).throw(SystemExit(message))):
            if succeeds:
                qemu.unlock_qa_session_if_needed("/fake", [1,2,3,4])
            else:
                with self.assertRaises(SystemExit):
                    qemu.unlock_qa_session_if_needed("/fake", [1,2,3,4])
            return wake.call_count, swipe.call_count, [c.kwargs["keys"][0]["data"] for c in key.call_args_list]

    def test_unlocked_no_pin_input(self):
        self.assertEqual(self.run_unlock([False]), (0,0,[]))

    def test_locked_uses_native_swipe_pin_return_and_actual_unlock(self):
        self.assertEqual(self.run_unlock([True,True,False]), (1,1,["1","2","3","4","ret"]))

    def test_unknown_or_changed_state_never_sends_pin(self):
        self.assertEqual(self.run_unlock([None],False), (0,0,[]))
        self.assertEqual(self.run_unlock([True,None],False), (1,1,[]))

    def test_actual_unlock_must_succeed_no_second_pin_attempt(self):
        self.assertEqual(self.run_unlock([True,True,True],False), (1,1,["1","2","3","4","ret"]))


if __name__ == "__main__":
    unittest.main()
