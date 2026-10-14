"""Decides before every scroll whether it is still safe to send input."""
import threading
import time
import winsound

from . import win32


class Guard:
    """Ctrl+Alt+Q aborts. Ctrl+Alt+P pauses and resumes. Lost focus or a moved mouse pauses."""

    def __init__(self, view, log=print):
        self.view = view
        self.log = log
        self.abort = threading.Event()
        self.paused = threading.Event()
        self.hotkeys = win32.Hotkeys({"Q": self.abort.set, "P": self._toggle_pause})

    def __enter__(self):
        self.hotkeys.start()
        return self

    def __exit__(self, *_):
        self.hotkeys.stop()

    def _toggle_pause(self):
        if self.paused.is_set():
            self.paused.clear()
        else:
            self.paused.set()

    def ok(self):
        """True to carry on, False to stop. Blocks while paused."""
        if self.abort.is_set() or not self.view.exists():
            return False
        reason = None
        if self.paused.is_set():
            reason = "you pressed pause"
        elif not self.view.is_foreground():
            reason = "the target window lost focus"
        elif self.view.cursor_moved():
            reason = "the mouse moved"
        if reason is None:
            return True

        self.paused.set()
        self.log(f"Paused: {reason}. Ctrl+Alt+P resumes, Ctrl+Alt+Q stops.")
        winsound.MessageBeep()
        while self.paused.is_set():
            if self.abort.is_set():
                return False
            time.sleep(0.1)
        self.view.activate()
        self.view.park()
        time.sleep(0.3)
        self.log("Resumed.")
        return not self.abort.is_set()
