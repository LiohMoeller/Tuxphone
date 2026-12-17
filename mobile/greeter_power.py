"""Pure power-key press/release state for the pre-login Wayland greeter."""
import time

class PowerKey:
    def __init__(self, clock=time.monotonic, long_press_seconds=1.2):
        self.clock = clock
        self.long_press_seconds = long_press_seconds
        self.pressed_at = None

    def reset(self):
        self.pressed_at = None

    def press(self, eligible):
        if eligible and self.pressed_at is None:
            self.pressed_at = self.clock()

    def release(self, eligible):
        start = self.pressed_at
        self.reset()
        if not eligible or start is None:
            return None
        return "suspend" if self.clock() - start >= self.long_press_seconds else "blank"
