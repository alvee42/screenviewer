"""The capture loop: scroll, wait for stillness, measure, save, repeat until the end."""
import time
from dataclasses import dataclass

from .overlap import Match, measure_shift
from .settle import wait_settled

TARGET_SHARE = 0.72   # share of the region each move should travel, leaving ~a quarter as overlap
TOO_FAR = 0.85
TOO_SHORT = 0.5
MAX_NOTCHES = 40
END_TRIES = 3         # unmoved scrolls in a row before the content is declared finished
SCROLL_LAG = 0.15     # s for the app to begin moving before stillness is checked
PROGRESS_EVERY = 10


@dataclass
class Limits:
    max_frames: int = 5000
    max_seconds: float = 3 * 3600
    max_bytes: int = 5 * 1024**3


def notches_for(px_per_notch, height):
    return max(1, min(MAX_NOTCHES, round(TARGET_SHARE * height / px_per_notch)))


def run_capture(view, session, guard, direction, notches, limits=None,
                settle=wait_settled, sleep=time.sleep, log=print):
    """Capture until the content ends, a limit is hit, or the guard says stop. Returns the reason."""
    limits = limits or Limits()
    height = view.height
    started = time.monotonic()

    def advance(previous, expected):
        """Scroll until the view moves. Returns (frame, settle_flag, settle_ms, match) or a stop reason."""
        for attempt in range(END_TRIES):
            if not guard.ok():
                return "aborted"
            view.scroll(notches, direction)
            sleep(SCROLL_LAG)
            for wait in (0, 2**attempt):
                # A slow app can settle before it has moved at all, so look twice before scrolling again.
                sleep(wait)
                frame, flag, waited = settle(view.grab)
                match = measure_shift(previous, frame, direction, expected)
                if match.shift != 0:
                    return frame, flag, waited, match
        return "end of content"

    frame, flag, waited = settle(view.grab)
    position, index, expected = 0, 0, None
    session.add_frame(0, frame, _record(position, Match(0, 1.0), waited, notches, [flag]))

    while True:
        if index + 1 >= limits.max_frames:
            return "frame limit"
        if time.monotonic() - started > limits.max_seconds:
            return "time limit"
        if session.bytes_written > limits.max_bytes:
            return "disk limit"

        result = advance(frame, expected)
        if isinstance(result, str):
            return result
        frame, flag, waited, match = result
        flags = [flag, match.flag]
        used = notches
        if match.shift is None:
            # Nothing lines up, so content may have been skipped. Keep the frame whole and slow down.
            flags.append("gap")
            step = height
            notches = max(1, notches // 2)
        else:
            step = expected = match.shift
            if step > TOO_FAR * height and notches > 1:
                notches -= 1
            elif step < TOO_SHORT * height and notches < MAX_NOTCHES:
                notches += 1
        position += step if direction == "down" else -step
        index += 1
        session.add_frame(index, frame, _record(position, match, waited, used, flags))
        if index % PROGRESS_EVERY == 0:
            log(f"  frame {index:>5}   moved {step:>5} px   position {position:>9,} px")


def _record(position, match, settle_ms, notches, flags):
    return {
        "t": round(time.time(), 2),
        "pos": position,
        "shift": match.shift,
        "score": round(match.score, 3),
        "settle_ms": settle_ms,
        "notches": notches,
        "flags": [f for f in flags if f],
    }
