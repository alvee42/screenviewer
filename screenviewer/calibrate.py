"""Learn how far one wheel notch moves this app, and which rows never move."""
from dataclasses import dataclass
from statistics import median

import cv2
import numpy as np

from .overlap import measure_shift

TRIAL_SCROLLS = 3
SAME_ROW = 2         # max gray-level difference for a row to count as unmoved
ROW_DETAIL = 4.0     # spread within a row above which it carries content
MAX_FIXED_SHARE = 0.4


class CalibrationError(Exception):
    pass


@dataclass
class Calibration:
    px_per_notch: float
    top: int     # fixed rows at the top of the region
    bottom: int  # fixed rows at the bottom


def _fixed_margins(frames):
    """Rows at the top and bottom edges that stayed identical while the content moved."""
    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.int16) for f in frames]
    same = np.ones(grays[0].shape[0], dtype=bool)
    for a, b in zip(grays, grays[1:]):
        same &= np.abs(a - b).max(axis=1) <= SAME_ROW
    detailed = grays[0].std(axis=1) > ROW_DETAIL

    def margin(same_rows, detailed_rows):
        # Walk in from the edge while rows are unmoved; the fixed band ends at its last
        # row with content, so plain background that happens to match is not swallowed.
        size = 0
        for row, unmoved in enumerate(same_rows):
            if not unmoved:
                break
            if detailed_rows[row]:
                size = row + 1
        return size

    top, bottom = margin(same, detailed), margin(same[::-1], detailed[::-1])
    if top + bottom > MAX_FIXED_SHARE * len(same):
        return 0, 0
    return top, bottom


def calibrate(view, direction, settle):
    """Scroll a few single notches, measure them, then scroll back to the start."""
    frames = [settle(view.grab)[0]]
    shifts = []
    for _ in range(TRIAL_SCROLLS):
        view.scroll(1, direction)
        frames.append(settle(view.grab)[0])
        match = measure_shift(frames[-2], frames[-1], direction)
        if match.shift:
            shifts.append(match.shift)
        else:
            frames.pop()  # an unmoved or unmatched frame says nothing about fixed rows
    if not shifts:
        raise CalibrationError(
            f"Scrolling {direction} did not move the view. Check the region covers the "
            "scrolling pane and that there is content in that direction."
        )
    top, bottom = _fixed_margins(frames)
    view.scroll(TRIAL_SCROLLS, "down" if direction == "up" else "up")
    settle(view.grab)
    return Calibration(float(median(shifts)), top, bottom)
