"""The scrolling rectangle of one window: grab its pixels, scroll it, watch its focus."""
import time

import mss
import numpy as np

from . import win32

PARK_INSET = 4       # px in from the region's right edge where the cursor waits
CURSOR_SLACK = 3     # px the cursor may drift before it counts as the user moving it
NOTCH_SPACING = 0.01  # s between wheel notches so the app sees separate events


class WindowView:
    def __init__(self, hwnd, region):
        """region is (x, y, width, height) relative to the window's client area."""
        self.hwnd = hwnd
        self.region = tuple(region)
        self._screen = mss.mss()
        self._parked_at = None

    @property
    def height(self):
        return self.region[3]

    def screen_rect(self):
        left, top, _, _ = win32.client_rect(self.hwnd)
        x, y, width, height = self.region
        return left + x, top + y, width, height

    def grab(self):
        """Current pixels of the region as a BGR array."""
        left, top, width, height = self.screen_rect()
        shot = self._screen.grab({"left": left, "top": top, "width": width, "height": height})
        return np.ascontiguousarray(np.asarray(shot)[:, :, :3])

    def shrink(self, top, bottom):
        """Drop fixed rows from the top and bottom of the region."""
        x, y, width, height = self.region
        self.region = (x, y + top, width, height - top - bottom)

    def park(self):
        """Rest the cursor at the region's edge: over the pane for the wheel, away from the messages."""
        left, top, width, height = self.screen_rect()
        self._parked_at = (left + width - PARK_INSET, top + height // 2)
        win32.set_cursor(*self._parked_at)

    def cursor_moved(self):
        if self._parked_at is None:
            return False
        x, y = win32.cursor_pos()
        return abs(x - self._parked_at[0]) > CURSOR_SLACK or abs(y - self._parked_at[1]) > CURSOR_SLACK

    def scroll(self, notches, direction):
        step = 1 if direction == "up" else -1
        for _ in range(notches):
            win32.wheel(step)
            time.sleep(NOTCH_SPACING)

    def exists(self):
        return win32.window_exists(self.hwnd)

    def is_foreground(self):
        return win32.foreground_window() == self.hwnd

    def activate(self):
        return win32.activate(self.hwnd)
