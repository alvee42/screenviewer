"""End-to-end checks against a simulated scrolling window."""
import random
import string
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from screenviewer.calibrate import CalibrationError, calibrate
from screenviewer.loop import notches_for, run_capture
from screenviewer.overlap import measure_shift
from screenviewer.session import Session, read_jsonl, read_png
from screenviewer.settle import wait_settled
from screenviewer.stitch import stitch

WIDTH, VIEW_HEIGHT = 640, 800
BACKGROUND = (56, 51, 49)


def make_page(height=14000, seed=1):
    """A tall chat-like page: runs of text lines, blank gaps, and one tall noisy image."""
    rng = random.Random(seed)
    page = np.full((height, WIDTH, 3), BACKGROUND, np.uint8)
    y = 30
    image_at = height // 2
    while y < height - 60:
        if image_at and y > image_at:
            block = np.random.default_rng(seed).integers(0, 255, (2600, 360, 3), np.uint8)
            page[y : y + 2600, 70:430] = block[: max(0, min(2600, height - y))]
            y += 2640
            image_at = None
            continue
        for _ in range(rng.randint(1, 6)):
            text = "".join(rng.choice(string.ascii_letters + "    ") for _ in range(rng.randint(8, 52)))
            cv2.putText(page, text, (70, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (220, 222, 225), 1, cv2.LINE_AA)
            y += 22
        y += rng.randint(14, 60)
    return page


class FakeView:
    """Stands in for WindowView: a viewport over a page, with uneven scroll steps."""

    def __init__(self, page, y=0, px_per_notch=97, jitter=5, sticky=0, seed=7):
        self.page, self.y = page, y
        self.px, self.jitter, self.sticky = px_per_notch, jitter, sticky
        self.rng = random.Random(seed)
        self.top = self.bottom = 0

    @property
    def height(self):
        return VIEW_HEIGHT - self.top - self.bottom

    def grab(self):
        frame = self.page[self.y : self.y + VIEW_HEIGHT].copy()
        if self.sticky:
            frame[: self.sticky] = (30, 30, 30)
            cv2.putText(frame, "# course-notes", (20, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
            frame[self.sticky - 1] = (90, 90, 90)
            frame[self.sticky - 1, ::2] = (20, 20, 20)
        return frame[self.top : VIEW_HEIGHT - self.bottom]

    def scroll(self, notches, direction):
        moved = sum(self.px + self.rng.randint(-self.jitter, self.jitter) for _ in range(notches))
        self.y += moved if direction == "down" else -moved
        self.y = max(0, min(len(self.page) - VIEW_HEIGHT, self.y))

    def shrink(self, top, bottom):
        self.top += top
        self.bottom += bottom


class AlwaysOk:
    def ok(self):
        return True


def no_sleep(_):
    pass


def settle(grab):
    return wait_settled(grab, sleep=no_sleep)


def capture(view, direction):
    calibration = calibrate(view, direction, settle)
    view.shrink(calibration.top, calibration.bottom)
    start_y = view.y
    directory = tempfile.mkdtemp()
    session = Session.create(directory, "test", {})
    reason = run_capture(view, session, AlwaysOk(), direction, notches_for(calibration.px_per_notch, view.height),
                         settle=settle, sleep=no_sleep, log=lambda _: None)
    stitch(session.dir, log=lambda _: None)
    tiles = read_jsonl(session.dir / "tiles.jsonl")
    strip = np.vstack([read_png(session.dir / "tiles" / t["file"]) for t in tiles])
    return calibration, start_y, reason, session, tiles, strip


@pytest.fixture(scope="module")
def page():
    return make_page()


@pytest.mark.parametrize("shift", [1, 37, 400, 700])
@pytest.mark.parametrize("direction", ["down", "up"])
def test_measures_exact_shift(page, shift, direction):
    a = page[3000 : 3000 + VIEW_HEIGHT]
    b = page[3000 + shift : 3000 + shift + VIEW_HEIGHT]
    previous, current = (a, b) if direction == "down" else (b, a)
    match = measure_shift(previous, current, direction)
    assert match.shift == shift and match.flag is None


def test_unmoved_and_unrelated_frames(page):
    frame = page[3000 : 3000 + VIEW_HEIGHT]
    assert measure_shift(frame, frame, "down").shift == 0
    assert measure_shift(frame, page[9000 : 9000 + VIEW_HEIGHT], "down").shift is None


def test_scrolling_down_rebuilds_the_page(page):
    _, start_y, reason, session, tiles, strip = capture(FakeView(page), "down")
    assert reason == "end of content"
    assert np.array_equal(strip, page[start_y:])
    assert not any(f["flags"] for f in read_jsonl(session.dir / "frames.jsonl"))


def test_scrolling_up_rebuilds_the_page(page):
    view = FakeView(page, y=len(page) - VIEW_HEIGHT)
    _, start_y, reason, _, _, strip = capture(view, "up")
    assert reason == "end of content"
    assert np.array_equal(strip, page[: start_y + VIEW_HEIGHT])


def test_sticky_header_is_trimmed(page):
    calibration, start_y, _, _, _, strip = capture(FakeView(page, sticky=40), "down")
    assert calibration.top == 40 and calibration.bottom == 0
    assert np.array_equal(strip, page[start_y + 40 :])


def test_tiles_cut_on_blank_rows_except_inside_the_image(page):
    _, start_y, _, _, tiles, _ = capture(FakeView(page), "down")
    hard = [t for t in tiles if t["flags"]]
    for tile in tiles[:-1]:
        row = page[start_y + tile["strip_end"], 30:-30].astype(int)
        if not tile["flags"]:
            assert (row.max(axis=0) - row.min(axis=0)).max() <= 8
    assert 1 <= len(hard) <= 3  # only the 2600 px image forces cuts through content
    assert all(900 <= t["strip_end"] - t["strip_start"] <= 1950 for t in tiles[:-1])


def test_calibration_refuses_when_nothing_scrolls(page):
    with pytest.raises(CalibrationError):
        calibrate(FakeView(page, y=len(page) - VIEW_HEIGHT), "down", settle)
