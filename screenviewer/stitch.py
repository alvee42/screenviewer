"""Turn overlapping frames into non-overlapping tiles cut between messages."""
from pathlib import Path

import numpy as np

from .session import append_jsonl, read_jsonl, read_png, write_png

TILE_HEIGHT = 1500
CUT_EARLIEST = 0.6   # a cut may land between these shares of TILE_HEIGHT
CUT_LATEST = 1.3
FLAT_RANGE = 8       # max spread of pixel values across a row of plain background
EDGE_SKIP = 0.04     # share of the width ignored at each side (scrollbars, gutters)


def _row_spread(rows):
    """Per-row spread of pixel values across the middle of the width, worst colour channel."""
    skip = int(rows.shape[1] * EDGE_SKIP)
    middle = rows[:, skip : rows.shape[1] - skip]
    return (middle.max(axis=1).astype(np.int16) - middle.min(axis=1)).max(axis=1)


def find_cut(rows, target=TILE_HEIGHT):
    """Pick the row to cut at. Returns (row, clean); clean is False if content had to be sliced."""
    low, high = int(target * CUT_EARLIEST), min(int(target * CUT_LATEST), len(rows))
    spread = _row_spread(rows[low:high])
    flat = np.flatnonzero(spread <= FLAT_RANGE)
    if len(flat):
        return low + int(flat[np.abs(flat + low - target).argmin()]), True
    return low + int(spread.argmin()), False


def stitch(session_dir, log=print):
    """Write tiles/ and tiles.jsonl for a session. Returns the number of tiles."""
    session_dir = Path(session_dir)
    frames = read_jsonl(session_dir / "frames.jsonl")
    tiles_dir = session_dir / "tiles"
    tiles_dir.mkdir(exist_ok=True)
    for old in tiles_dir.glob("*.png"):
        old.unlink()
    index_path = session_dir / "tiles.jsonl"
    index_path.unlink(missing_ok=True)

    # A gap frame starts a new segment: its position is a guess, so nothing is merged across it.
    segment = 0
    for frame in frames:
        segment += "gap" in frame["flags"]
        frame["segment"] = segment
    origin = min(f["pos"] for f in frames)
    frames.sort(key=lambda f: f["pos"])

    state = {"rows": None, "start": 0, "chunks": [], "count": 0}

    def emit(height, clean):
        tile = state["rows"][:height]
        start, end = state["start"], state["start"] + height
        state["count"] += 1
        name = f"{state['count']:04d}.png"
        write_png(tiles_dir / name, tile)
        append_jsonl(index_path, {
            "tile": state["count"],
            "file": name,
            "strip_start": start,
            "strip_end": end,
            "frames": sorted({i for i, a, b in state["chunks"] if a < end and b > start}),
            "flags": [] if clean else ["hard-cut"],
        })
        state["rows"] = state["rows"][height:]
        state["start"] = end
        state["chunks"] = [c for c in state["chunks"] if c[2] > end]

    def flush():
        if state["rows"] is not None and len(state["rows"]):
            emit(len(state["rows"]), True)
        state["rows"] = None

    current_segment = None
    end = 0
    for frame in frames:
        image = read_png(session_dir / "frames" / frame["file"])
        top = frame["pos"] - origin
        if frame["segment"] != current_segment or top > end:
            flush()
            current_segment, end = frame["segment"], top
            state["start"] = top
        covered = end - top  # rows of this frame an earlier frame already supplied
        if covered >= len(image):
            continue
        fresh = image[covered:]
        state["rows"] = fresh if state["rows"] is None else np.vstack([state["rows"], fresh])
        state["chunks"].append((frame["i"], end, top + len(image)))
        end = top + len(image)
        while len(state["rows"]) >= TILE_HEIGHT * CUT_LATEST:
            emit(*find_cut(state["rows"]))
    flush()
    log(f"Stitched {len(frames)} frames into {state['count']} tiles.")
    return state["count"]
