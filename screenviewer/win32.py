"""Thin ctypes wrappers over the Win32 calls the tool needs."""
import ctypes
import threading
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

HWND = wintypes.HWND
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, HWND, wintypes.LPARAM)

INPUT_MOUSE = 0
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x0008, 0x4000
DWMWA_CLOAKED = 14
SW_RESTORE = 9
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class INPUT(ctypes.Structure):
    # MOUSEINPUT is the largest member of the real union, so it alone gives the right size.
    _fields_ = [("type", wintypes.DWORD), ("mi", MOUSEINPUT)]


user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.IsWindow.argtypes = [HWND]
user32.IsWindowVisible.argtypes = [HWND]
user32.IsIconic.argtypes = [HWND]
user32.GetWindowTextLengthW.argtypes = [HWND]
user32.GetWindowTextW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClientRect.argtypes = [HWND, ctypes.POINTER(wintypes.RECT)]
user32.ClientToScreen.argtypes = [HWND, ctypes.POINTER(wintypes.POINT)]
user32.GetForegroundWindow.restype = HWND
user32.SetForegroundWindow.argtypes = [HWND]
user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.RegisterHotKey.argtypes = [HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.UnregisterHotKey.argtypes = [HWND, ctypes.c_int]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), HWND, wintypes.UINT, wintypes.UINT]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
dwmapi.DwmGetWindowAttribute.argtypes = [HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]


def set_dpi_aware():
    """Make coordinates physical pixels so regions and captures agree under display scaling."""
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
    except (AttributeError, OSError):
        user32.SetProcessDPIAware()


def list_windows():
    """Visible, titled top-level windows as (hwnd, title)."""
    found = []

    @WNDENUMPROC
    def visit(hwnd, _):
        length = user32.GetWindowTextLengthW(hwnd)
        if not user32.IsWindowVisible(hwnd) or length == 0:
            return True
        cloaked = wintypes.DWORD()
        dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if cloaked.value:
            return True
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        found.append((hwnd, title.value))
        return True

    user32.EnumWindows(visit, 0)
    return found


def window_title(hwnd):
    length = user32.GetWindowTextLengthW(hwnd)
    title = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, title, length + 1)
    return title.value


def window_exists(hwnd):
    return bool(user32.IsWindow(hwnd))


def client_rect(hwnd):
    """Client area as (left, top, width, height) in screen pixels."""
    rect = wintypes.RECT()
    origin = wintypes.POINT(0, 0)
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return origin.x, origin.y, rect.right, rect.bottom


def foreground_window():
    return user32.GetForegroundWindow() or 0


def activate(hwnd):
    """Bring a window to the front. Returns True if it ended up in the foreground."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    if foreground_window() != hwnd:
        # Windows refuses the switch unless this process recently received input; an Alt tap counts.
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        user32.SetForegroundWindow(hwnd)
    return foreground_window() == hwnd


def cursor_pos():
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def set_cursor(x, y):
    user32.SetCursorPos(int(x), int(y))


def wheel(notches):
    """Send one wheel notch. Positive scrolls up, negative scrolls down."""
    delta = (WHEEL_DELTA * notches) & 0xFFFFFFFF
    event = INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, delta, MOUSEEVENTF_WHEEL, 0, 0))
    user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT))


MODIFIERS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}
NAMED_KEYS = {"pause": 0x13, "scrolllock": 0x91, "insert": 0x2D, "home": 0x24, "end": 0x23,
              "pageup": 0x21, "pagedown": 0x22, "printscreen": 0x2C}


def parse_hotkey(spec):
    """'F13', 'ctrl+alt+s', or a bare letter (meaning Ctrl+Alt+letter). Returns (modifiers, vk)."""
    if len(spec) == 1:
        return MOD_CONTROL | MOD_ALT, ord(spec.upper())
    *mods, key = [part.strip().lower() for part in spec.split("+")]
    try:
        modifiers = sum(MODIFIERS[m] for m in mods)
    except KeyError as error:
        raise ValueError(f"unknown modifier {error.args[0]!r} in {spec!r}") from None
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    elif len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key in NAMED_KEYS:
        vk = NAMED_KEYS[key]
    else:
        raise ValueError(f"unknown key {key!r} in {spec!r}")
    return modifiers, vk


class Hotkeys:
    """Global hotkeys, each bound to a callback run on a listener thread.

    Keys are specs for parse_hotkey; a bare letter means Ctrl+Alt+letter.
    """

    def __init__(self, bindings):
        self._bindings = list(bindings.items())
        self._thread_id = None
        self._ready = threading.Event()
        self.failed = []
        self._thread = threading.Thread(target=self._listen, daemon=True)

    def start(self):
        self._thread.start()
        self._ready.wait()
        return self

    def stop(self):
        if self._thread_id is not None:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=1)

    def _listen(self):
        # RegisterHotKey delivers to the registering thread, so register and pump here.
        self._thread_id = kernel32.GetCurrentThreadId()
        for hotkey_id, (spec, _) in enumerate(self._bindings):
            modifiers, vk = parse_hotkey(spec)
            if not user32.RegisterHotKey(None, hotkey_id, modifiers | MOD_NOREPEAT, vk):
                self.failed.append(spec)
        self._ready.set()
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY and message.wParam < len(self._bindings):
                self._bindings[message.wParam][1]()
        for hotkey_id in range(len(self._bindings)):
            user32.UnregisterHotKey(None, hotkey_id)
