"""Command line: windows, snap, new, watch, stitch."""
import argparse
import queue
import sys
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
from .watch import POLL, Watcher

CAPTURES = Path(__file__).resolve().parent.parent / "captures"
BLACK_LEVEL = 8
COUNTDOWN = 3
BACKUP_HOTKEY = "ctrl+alt+s"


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


def channel_name(title):
    """'#general | My Server - Discord' -> 'general'; other titles are used as they are."""
    return title.split(" | ")[0].lstrip("#").strip() or "session"


def cmd_watch(args):
    """Wait in the background; the hotkey starts and stops hand-scrolled sessions."""
    keys = [args.hotkey] if args.hotkey.lower() == BACKUP_HOTKEY else [args.hotkey, BACKUP_HOTKEY]
    try:
        for key in keys:
            win32.parse_hotkey(key)
    except ValueError as error:
        raise SystemExit(f"Bad --hotkey: {error}")
    view, title = _target(args)

    events = queue.Queue()
    bindings = {key: (lambda: events.put("toggle")) for key in keys}
    bindings["Q"] = lambda: events.put("quit")
    hotkeys = win32.Hotkeys(bindings).start()
    working = [key for key in keys if key not in hotkeys.failed]
    for key in hotkeys.failed:
        print(f"Could not register {key}; another program holds it.")
    if not working or "Q" in hotkeys.failed:
        hotkeys.stop()
        raise SystemExit("Need a working start/stop key and Ctrl+Alt+Q to run.")

    print()
    print(f"Ready. Press {' or '.join(k.upper() for k in working)} to start a session, "
          "scroll at your own pace, press it again to stop.")
    print("Ctrl+Alt+Q quits. Leave this window open in the background.")
    watcher = session = None

    def start():
        nonlocal watcher, session
        current = win32.window_title(view.hwnd)
        session = Session.create(CAPTURES, f"{args.name or channel_name(current)} {datetime.now():%H%M%S}", {
            "window": current,
            "region": list(view.region),
            "direction": "manual",
            "started": datetime.now().isoformat(timespec="seconds"),
        })
        watcher = Watcher(view, session, active=view.is_foreground,
                          warn=lambda: winsound.Beep(300, 120))
        winsound.Beep(880, 120)
        print(f"Recording into {session.dir.name}. Scroll away.")

    def finish():
        nonlocal watcher, session
        frames, gaps = watcher.finish()
        session.update(stopped="hotkey", ended=datetime.now().isoformat(timespec="seconds"))
        winsound.Beep(523, 100)
        winsound.Beep(392, 160)
        print(f"Stopped. {frames} screenshots" + (f", {gaps} possible gaps." if gaps else "."))
        if frames:
            stitch(session.dir)
        print(f"Saved to {session.dir}")
        print(f"Press {working[0].upper()} for another session, or Ctrl+Alt+Q to quit.")
        watcher = session = None

    try:
        while True:
            try:
                event = events.get(timeout=POLL if watcher else 0.5)
            except queue.Empty:
                event = None
            if event == "quit":
                break
            if event == "toggle":
                start() if watcher is None else finish()
            elif watcher is not None and view.exists():
                watcher.poll()
    except KeyboardInterrupt:
        pass
    finally:
        if watcher is not None:
            finish()
        hotkeys.stop()
    print("Bye.")


def cmd_stitch(args):
    stitch(args.session)


def main(argv=None):
    # Window titles (Discord channels especially) carry emoji the legacy console codepage can't print.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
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

    watch = commands.add_parser("watch", help="hotkey starts/stops sessions while you scroll by hand")
    watch.add_argument("name", nargs="?", help="session folder name; default is the Discord channel")
    add_target_options(watch)
    watch.add_argument("--hotkey", default="F13",
                       help="start/stop key, e.g. F13 (default) or ctrl+shift+f9; Ctrl+Alt+S always works too")
    watch.set_defaults(run=cmd_watch)

    restitch = commands.add_parser("stitch", help="rebuild the tiles of an existing session")
    restitch.add_argument("session", help="path to the session folder")
    restitch.set_defaults(run=cmd_stitch)

    args = parser.parse_args(argv)
    return args.run(args)
