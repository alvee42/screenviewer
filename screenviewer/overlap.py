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
BAND = 96            # rows of the current frame searched for in the previous one to shortlist shifts
BANDS = 3
TOP_HITS = 5         # best-matching positions kept per band


@dataclass
class Match:
    shift: int | None  # px the content travelled in the scroll direction; None if unknown
    score: float
    flag: str | None = None


def signature(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (BINS, gray.shape[0]), interpolation=cv2.INTER_AREA).astype(np.float32)


def _score(prev, cur, prev_detail, cur_detail, shift, fixed=None):
    """(score, mean error) of one shift, or None if too few content rows overlap.

    Rows in `fixed` stayed put on screen (a pinned banner, a floating button), so they
    cannot vouch for any shift other than zero.
    """
    height = len(prev)
    error = np.abs(prev[shift:] - cur[: height - shift]).mean(axis=1)
    if shift and fixed is not None:
        prev_detail, cur_detail = prev_detail & ~fixed, cur_detail & ~fixed
    content = prev_detail[shift:] | cur_detail[: height - shift]
    content_rows = int(content.sum())
    if content_rows < MIN_DETAIL_ROWS:
        return None
    return float(((error < ROW_TOLERANCE) & content).sum()) / content_rows, float(error.mean())


def _shortlist(prev, cur, cur_detail):
    """Shifts worth scoring: where bands of detailed rows from the current frame reappear in the previous one."""
    height = len(prev)
    if height < BAND + MIN_OVERLAP:
        return None
    detail = np.concatenate([[0], np.cumsum(cur_detail)])
    starts = np.arange(0, height - BAND + 1, 16)
    richness = detail[starts + BAND] - detail[starts]
    # Bands near the top can be found at large shifts too, so favour them, then the richest band anywhere.
    top = starts[starts <= height // 3]
    picks = list(top[np.argsort(-richness[: len(top)], kind="stable")[: BANDS - 1]])
    picks.append(starts[int(np.argmax(richness))])
    shifts = set()
    for start in dict.fromkeys(int(p) for p in picks):
        if richness[start // 16] < MIN_DETAIL_ROWS // 2:
            continue
        result = cv2.matchTemplate(prev, cur[start : start + BAND], cv2.TM_SQDIFF)[:, 0]
        kept = []
        for y in np.argsort(result):
            if all(abs(int(y) - k) > RIVAL_DISTANCE for k in kept):
                kept.append(int(y))
            if len(kept) == TOP_HITS:
                break
        for y in kept:
            for shift in (y - start - 1, y - start, y - start + 1):
                if 0 <= shift <= height - MIN_OVERLAP:
                    shifts.add(shift)
    return sorted(shifts)


def _pick(candidates, expected):
    score, _, shift = max(candidates, key=lambda c: (c[0], -c[1]))
    rivals = [c for c in candidates if abs(c[2] - shift) > RIVAL_DISTANCE and c[0] >= score - RIVAL_MARGIN]
    if not rivals:
        return Match(shift, score)
    # Repeating content lines up at several shifts; the last known step is the best tiebreak.
    if expected is not None:
        score, _, shift = min(rivals + [(score, 0.0, shift)], key=lambda c: abs(c[2] - expected))
    return Match(shift, score, "ambiguous")


def measure_shift(previous, current, direction, expected=None):
    """Find the shift that lines the two frames up.

    Candidate shifts are scored by the share of content rows that agree; blank rows are
    ignored because they agree at every shift. A quick template search shortlists the
    candidates; only when none of them fits is every shift tried.
    """
    prev, cur = signature(previous), signature(current)
    if direction == "up":
        # Flipping both makes an upward scroll look like a downward one.
        prev, cur = np.ascontiguousarray(prev[::-1]), np.ascontiguousarray(cur[::-1])
    height = len(prev)
    if np.abs(prev - cur).max() < 1.0:
        return Match(0, 1.0)

    prev_detail = prev.std(axis=1) > DETAIL
    cur_detail = cur.std(axis=1) > DETAIL
    fixed = (np.abs(prev - cur).mean(axis=1) < ROW_TOLERANCE) & (prev_detail | cur_detail)

    def scan(shifts):
        candidates, best_seen = [], 0.0
        for shift in shifts:
            scored = _score(prev, cur, prev_detail, cur_detail, shift, fixed)
            if scored is None:
                continue
            best_seen = max(best_seen, scored[0])
            if scored[0] >= ACCEPT:
                candidates.append((scored[0], scored[1], shift))
        return candidates, best_seen

    shortlist = _shortlist(prev, cur, cur_detail & ~fixed)
    candidates = scan(shortlist)[0] if shortlist else []
    if candidates:
        return _pick(candidates, expected)
    candidates, best_seen = scan(range(0, height - MIN_OVERLAP + 1))
    if candidates:
        return _pick(candidates, expected)
    blank = int((prev_detail | cur_detail).sum()) < MIN_DETAIL_ROWS
    return Match(None, best_seen, "blank" if blank else "no-match")
