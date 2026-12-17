import unittest
from greeter_power import PowerKey

class TestPowerKey(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.key = PowerKey(clock=lambda: self.now)
    def test_short_press_blanks_without_suspend(self):
        self.key.press(True)
        self.now = 0.2
        self.assertEqual(self.key.release(True), "blank")
        self.assertIsNone(self.key.release(True))
    def test_long_press_suspends(self):
        self.key.press(True)
        self.now = 1.4
        self.assertEqual(self.key.release(True), "suspend")
    def test_wake_release_does_not_blank_or_suspend(self):
        self.assertIsNone(self.key.release(True))
    def test_busy_or_setup_ignored(self):
        self.key.press(False)
        self.assertIsNone(self.key.release(True))
        self.key.press(True)
        self.assertIsNone(self.key.release(False))
    def test_focus_loss_discards_stale_press(self):
        self.key.press(True)
        self.key.reset()
        self.now = 3.0
        self.assertIsNone(self.key.release(True))

if __name__ == "__main__":
    unittest.main()
