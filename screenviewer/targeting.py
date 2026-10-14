"""Choosing the window and the rectangle inside it."""
import tkinter as tk

from . import win32

MIN_WIDTH, MIN_HEIGHT = 100, 200


def find_window(query):
    """Windows whose title contains the query, case-insensitively."""
    return [(hwnd, title) for hwnd, title in win32.list_windows() if query.lower() in title.lower()]


def choose_window(query=None):
    """Return (hwnd, title), asking on the console when the query does not settle it."""
    windows = find_window(query) if query else win32.list_windows()
    if not windows:
        raise SystemExit(f"No open window matches {query!r}." if query else "No open windows found.")
    if len(windows) == 1:
        return windows[0]
    for number, (_, title) in enumerate(windows, 1):
        print(f"  {number:>2}. {title}")
    while True:
        answer = input("Window number: ").strip()
        if answer.isdigit() and 1 <= int(answer) <= len(windows):
            return windows[int(answer) - 1]


def pick_region(hwnd):
    """Dim the window and let the user drag a box. Returns (x, y, w, h) in client pixels, or None."""
    left, top, width, height = win32.client_rect(hwnd)
    root = tk.Tk()
    root.overrideredirect(True)
    root.geometry(f"{width}x{height}+{left}+{top}")
    root.attributes("-alpha", 0.4)
    root.attributes("-topmost", True)
    canvas = tk.Canvas(root, bg="black", highlightthickness=0, cursor="crosshair")
    canvas.pack(fill="both", expand=True)
    canvas.create_text(
        width // 2, 28, fill="white", font=("Segoe UI", 13),
        text="Drag a box around the part that scrolls.  Enter or right-click accepts.  Esc cancels.",
    )
    drag = {"start": None, "box": None, "accepted": False}

    def press(event):
        drag["start"] = (event.x, event.y)

    def move(event):
        x0, y0 = drag["start"]
        x1 = min(max(event.x, 0), width)
        y1 = min(max(event.y, 0), height)
        drag["box"] = (min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
        canvas.delete("box")
        canvas.create_rectangle(x0, y0, x1, y1, outline="white", width=3, tags="box")

    def accept(_=None):
        box = drag["box"]
        if box and box[2] >= MIN_WIDTH and box[3] >= MIN_HEIGHT:
            drag["accepted"] = True
            root.destroy()

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", move)
    canvas.bind("<ButtonPress-3>", accept)
    root.bind("<Return>", accept)
    root.bind("<Escape>", lambda _: root.destroy())
    root.focus_force()
    root.mainloop()
    return drag["box"] if drag["accepted"] else None


def parse_region(text):
    """'x,y,w,h' as typed on the command line."""
    parts = [int(part) for part in text.split(",")]
    if len(parts) != 4:
        raise ValueError("region must be x,y,width,height")
    return tuple(parts)
