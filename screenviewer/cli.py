"""Command line: windows, snap, new, stitch."""
import argparse
import time
import winsound
from datetime import datetime
from pathlib import Path

from . import targeting, win32
from .calibrate import CalibrationError, calibrate
from .guard import Guard
from .loop import Limits, notches_for, run_capture
from .session import Session, read_jsonl, write_png
from .settle import wait_settled
from .stitch import stitch
from .view import WindowView

CAPTURES = Path(__file__).resolve().parent.parent / "captures"
BLACK_LEVEL = 8
COUNTDOWN = 3


def _target(args):
    """Resolve the window and region from the arguments, asking the user for what is missing."""
    hwnd, title = targeting.choose_window(args.window)
    print(f"Window: {title}")
    win32.activate(hwnd)
    time.sleep(0.3)
    region = targeting.parse_region(args.region) if args.region else targeting.pick_region(hwnd)
    if region is None:
        raise SystemExit("No region selected.")
    print(f"Region: {region[2]} x {region[3]} px at ({region[0]}, {region[1]})   "
          f"reuse with --region {','.join(map(str, region))}")
    view = WindowView(hwnd, region)
    win32.activate(hwnd)
    time.sleep(0.3)  # let the overlay disappear and the window repaint
    if view.grab().max() < BLACK_LEVEL:
        raise SystemExit("The region captured as solid black. This window blocks screen capture, "
                         "or the region is empty.")
    return view, title


def cmd_windows(_):
    for _, title in win32.list_windows():
        print(title)


def cmd_snap(args):
    view, _ = _target(args)
    folder = CAPTURES / "_snaps"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y-%m-%d_%H%M%S}.png"
    write_png(path, view.grab())
    print(f"Saved {path}")


def cmd_new(args):
    view, title = _target(args)
    direction = args.direction
    view.park()
    try:
        calibration = calibrate(view, direction, wait_settled)
    except CalibrationError as error:
        raise SystemExit(str(error))
    view.shrink(calibration.top, calibration.bottom)
    notches = notches_for(calibration.px_per_notch, view.height)
    overlap = max(0, 1 - notches * calibration.px_per_notch / view.height)

    print(f"One wheel notch moves {calibration.px_per_notch:.0f} px. "
          f"Each move is {notches} notches, keeping about {overlap:.0%} overlap.")
    if calibration.top or calibration.bottom:
        print(f"Fixed rows trimmed: {calibration.top} px at the top, {calibration.bottom} px at the bottom.")
    print(f"Scrolling {direction}. Ctrl+Alt+P pauses, Ctrl+Alt+Q stops. Moving the mouse also pauses.")
    input("Press Enter to start, then leave the mouse alone. ")

    session = Session.create(CAPTURES, args.name, {
        "window": title,
        "region": list(view.region),
        "direction": direction,
        "px_per_notch": calibration.px_per_notch,
        "started": datetime.now().isoformat(timespec="seconds"),
    })
    limits = Limits(args.max_frames, args.max_minutes * 60, int(args.max_gb * 1024**3))
    with Guard(view) as guard:
        if guard.hotkeys.failed:
            raise SystemExit(f"Could not register Ctrl+Alt+{'/'.join(guard.hotkeys.failed)}; "
                             "another program holds it. Not starting without a stop key.")
        for remaining in range(COUNTDOWN, 0, -1):
            print(f"  starting in {remaining}...")
            time.sleep(1)
        view.activate()
        view.park()
        time.sleep(0.2)
        reason = run_capture(view, session, guard, direction, notches, limits)

    session.update(stopped=reason, ended=datetime.now().isoformat(timespec="seconds"))
    winsound.MessageBeep()
    frames = read_jsonl(session.dir / "frames.jsonl")
    flagged = [f for f in frames if f["flags"]]
    print(f"Stopped: {reason}. {len(frames)} frames, {len(flagged)} flagged, "
          f"{session.bytes_written / 1024**2:.0f} MB.")
    gaps = [f["i"] for f in frames if "gap" in f["flags"]]
    if gaps:
        print(f"Possible missed content before frames: {gaps}")
    stitch(session.dir)
    print(f"Session folder: {session.dir}")


def cmd_stitch(args):
    stitch(args.session)


def main(argv=None):
    win32.set_dpi_aware()
    parser = argparse.ArgumentParser(prog="screenviewer", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add_target_options(sub):
        sub.add_argument("--window", help="part of the window title; omit to choose from a list")
        sub.add_argument("--region", help="x,y,width,height inside the window; omit to draw it")

    commands.add_parser("windows", help="list open windows").set_defaults(run=cmd_windows)

    snap = commands.add_parser("snap", help="save one picture of a region, to check capture works")
    add_target_options(snap)
    snap.set_defaults(run=cmd_snap)

    new = commands.add_parser("new", help="start a capture session")
    new.add_argument("name", help="session name, used for the output folder")
    add_target_options(new)
    new.add_argument("--direction", choices=["up", "down"], default="up",
                     help="up reads towards older content (default), down towards newer")
    new.add_argument("--max-frames", type=int, default=5000)
    new.add_argument("--max-minutes", type=float, default=180)
    new.add_argument("--max-gb", type=float, default=5)
    new.set_defaults(run=cmd_new)

    restitch = commands.add_parser("stitch", help="rebuild the tiles of an existing session")
    restitch.add_argument("session", help="path to the session folder")
    restitch.set_defaults(run=cmd_stitch)

    args = parser.parse_args(argv)
    return args.run(args)
