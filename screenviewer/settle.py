"""Wait until the view stops changing after a scroll."""
import time

import cv2
import numpy as np

PIXEL_CHANGE = 16      # gray levels a pixel must move for its row to count as changed
STILL_FRACTION = 0.02  # below this share of changed rows, the view is still
CALM_FRACTION = 0.35   # below this, only a patch is changing (a GIF, a spinner), not a scroll
STILL_POLLS = 2
CALM_POLLS = 8


def changed_rows(a, b):
    """Share of rows that differ visibly between two frames."""
    diff = cv2.absdiff(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), cv2.cvtColor(b, cv2.COLOR_BGR2GRAY))
    return float((diff.max(axis=1) > PIXEL_CHANGE).mean())


def wait_settled(grab, poll=0.1, timeout=5.0, sleep=time.sleep, clock=time.monotonic):
    """Poll until the view is still. Returns (frame, flag, waited_ms).

    flag is None when the view went fully still, "animated" when a small patch kept
    changing while the rest held, and "unsettled" when the timeout ran out.
    """
    start = clock()
    previous = grab()
    still = calm = 0
    while True:
        sleep(poll)
        frame = grab()
        changed = changed_rows(previous, frame)
        previous = frame
        still = still + 1 if changed < STILL_FRACTION else 0
        calm = calm + 1 if changed < CALM_FRACTION else 0
        waited_ms = int((clock() - start) * 1000)
        if still >= STILL_POLLS:
            return frame, None, waited_ms
        if calm >= CALM_POLLS:
            return frame, "animated", waited_ms
        if clock() - start > timeout:
            return frame, "unsettled", waited_ms
