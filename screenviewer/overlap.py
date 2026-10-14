"""Measure how far the content moved between two frames of the same region."""
from dataclasses import dataclass

import cv2
import numpy as np

BINS = 64            # each row is reduced to this many column averages
ROW_TOLERANCE = 3.0  # mean gray-level difference under which two rows are the same row
DETAIL = 4.0         # spread across a row's bins above which the row carries content
MIN_DETAIL_ROWS = 24
MIN_OVERLAP = 40
ACCEPT = 0.8         # share of content rows that must agree at the chosen shift
RIVAL_MARGIN = 0.05  # a different shift scoring this close makes the match ambiguous
RIVAL_DISTANCE = 6


@dataclass
class Match:
    shift: int | None  # px the content travelled in the scroll direction; None if unknown
    score: float
    flag: str | None = None


def signature(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (BINS, gray.shape[0]), interpolation=cv2.INTER_AREA).astype(np.float32)


def measure_shift(previous, current, direction, expected=None):
    """Find the shift that lines the two frames up.

    Every candidate shift is tried and scored by the share of content rows that agree.
    Blank rows are ignored because they agree at every shift.
    """
    prev, cur = signature(previous), signature(current)
    if direction == "up":
        # Flipping both makes an upward scroll look like a downward one.
        prev, cur = prev[::-1], cur[::-1]
    height = len(prev)
    if np.abs(prev - cur).max() < 1.0:
        return Match(0, 1.0)

    prev_detail = prev.std(axis=1) > DETAIL
    cur_detail = cur.std(axis=1) > DETAIL
    candidates = []  # (score, error, shift)
    best_seen = 0.0
    for shift in range(0, height - MIN_OVERLAP + 1):
        error = np.abs(prev[shift:] - cur[: height - shift]).mean(axis=1)
        content = prev_detail[shift:] | cur_detail[: height - shift]
        content_rows = int(content.sum())
        if content_rows < MIN_DETAIL_ROWS:
            continue
        score = float(((error < ROW_TOLERANCE) & content).sum()) / content_rows
        best_seen = max(best_seen, score)
        if score >= ACCEPT:
            candidates.append((score, float(error.mean()), shift))

    if not candidates:
        blank = int((prev_detail | cur_detail).sum()) < MIN_DETAIL_ROWS
        return Match(None, best_seen, "blank" if blank else "no-match")

    score, _, shift = max(candidates, key=lambda c: (c[0], -c[1]))
    rivals = [c for c in candidates if abs(c[2] - shift) > RIVAL_DISTANCE and c[0] >= score - RIVAL_MARGIN]
    if not rivals:
        return Match(shift, score)
    # Repeating content lines up at several shifts; the last known step is the best tiebreak.
    if expected is not None:
        score, _, shift = min(rivals + [(score, 0.0, shift)], key=lambda c: abs(c[2] - expected))
    return Match(shift, score, "ambiguous")
