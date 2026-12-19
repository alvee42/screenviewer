"""Watch a region while the user scrolls by hand, saving a frame whenever enough new content shows."""
import time

from .overlap import measure_shift
from .settle import CALM_FRACTION, changed_rows

SAVE_SHARE = 0.5   # mid-scroll, save once the content has moved this share of the view
REST_SHARE = 0.05  # when scrolling pauses, save if it moved at least this much
REST_POLLS = 2     # quiet polls in a row that count as a pause
POLL = 0.02        # s between looks at the screen (grabbing and matching add the rest)
PROGRESS_EVERY = 10


def measure_any(previous, current, hint):
    """Measure the shift without knowing which way the user scrolled. Returns (match, direction)."""
    first = measure_shift(previous, current, hint)
    if first.shift == 0 or (first.shift is not None and first.flag is None):
        return first, hint
    other = "down" if hint == "up" else "up"
    second = measure_shift(previous, current, other)
    if second.shift is not None and (first.shift is None or second.score > first.score):
        return second, other
    return first, hint


class Watcher:
    """One hand-scrolled session. Call poll() repeatedly, then finish()."""

    def __init__(self, view, session, active=lambda: True, log=print, warn=lambda: None):
        self.view, self.session = view, session
        self.active, self.log, self.warn = active, log, warn
        self.last = None       # last saved frame
        self.anchor = None     # (frame, pos) of the last frame reached by a measured move
        self.pending = None    # frame that matched nothing; saved as a gap only if scrolling continues from it
        self.previous = None   # frame from the previous poll
        self.quiet = 0
        self.index = -1
        self.pos = 0
        self.hint = "up"       # Discord history is usually read upwards
        self.gaps = 0
        self.paused = False

    def poll(self):
        if not self.active():
            # Another window is in front; what the region shows now is not the target.
            if not self.paused:
                self.log("  Paused: the target window is not in front. Click back into it to continue.")
            self.paused, self.previous, self.quiet = True, None, 0
            return
        if self.paused:
            self.log("  Resumed.")
            self.paused = False
        frame = self.view.grab()
        if self.last is None:
            self._save(frame, None, 0, [])
            self.anchor = (frame, self.pos)
            self.previous = frame
            return
        moving = self.previous is None or changed_rows(self.previous, frame) >= CALM_FRACTION
        self.previous = frame
        self.quiet = 0 if moving else self.quiet + 1
        if moving:
            self._consider(frame, SAVE_SHARE)
        elif self.quiet == REST_POLLS:
            self._consider(frame, REST_SHARE)

    def finish(self):
        """Save the final view if it holds anything new. Returns (frames, gaps)."""
        if self.last is not None and self.active():
            frame = self.view.grab()
            if not self._consider(frame, 0.0, final=True) and self.pending is not None:
                self._save_gap(frame)
        return self.index + 1, self.gaps

    def _consider(self, frame, share, final=False):
        """Save the frame if it shows enough new content. Returns False if it matched nothing."""
        match, direction = measure_any(self.last, frame, self.hint)
        if match.shift is None and self.anchor[0] is not self.last:
            # A popup or image preview dims the whole view; once it closes, the view lines up
            # with the frame from before it again, so nothing was skipped.
            match, direction = measure_any(self.anchor[0], frame, self.hint)
            if match.shift is not None:
                self.last, self.pos = self.anchor
        if match.shift is not None:
            self.pending = None
            if match.shift > 0 and (match.shift >= share * self.view.height or final):
                self.hint = direction
                self._save(frame, direction, match.shift, [match.flag], match.score)
                self.anchor = (frame, self.pos)
            return True
        if match.flag == "blank":
            return True
        if self.pending is not None:
            follow, _ = measure_any(self.pending, frame, self.hint)
            if follow.shift:
                # Scrolling carries on from the unmatched frame, so it was a real jump in content.
                self._save_gap(self.pending)
                self.pending = None
                return self._consider(frame, share, final)
        self.pending = frame
        return False

    def _save_gap(self, frame):
        self.gaps += 1
        self.log("  ! Scrolled too far between looks, or the page jumped. "
                 "Scroll back a little to cover the gap.")
        self.warn()
        self._save(frame, None, self.view.height, ["gap"], 0.0)
        self.anchor = (frame, self.pos)

    def _save(self, frame, direction, shift, flags, score=1.0):
        if self.index >= 0:
            self.pos += shift if (direction or self.hint) == "down" else -shift
        self.index += 1
        self.last = frame
        self.session.add_frame(self.index, frame, {
            "t": round(time.time(), 2),
            "pos": self.pos,
            "shift": None if "gap" in flags else shift,
            "score": round(score, 3),
            "direction": direction,
            "flags": [f for f in flags if f],
        })
        if self.index and self.index % PROGRESS_EVERY == 0:
            self.log(f"  {self.index} screenshots so far")
