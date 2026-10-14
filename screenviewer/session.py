"""One capture session on disk: session.json, frames/, frames.jsonl."""
import json
import re
from datetime import date
from pathlib import Path

import cv2
import numpy as np

PNG_PARAMS = [cv2.IMWRITE_PNG_COMPRESSION, 3]


def write_png(path, image):
    # imencode + write_bytes instead of imwrite, which fails on non-ASCII Windows paths.
    ok, data = cv2.imencode(".png", image, PNG_PARAMS)
    if not ok:
        raise OSError(f"could not encode {path}")
    Path(path).write_bytes(data.tobytes())
    return len(data)


def read_png(path):
    return cv2.imdecode(np.frombuffer(Path(path).read_bytes(), np.uint8), cv2.IMREAD_COLOR)


def append_jsonl(path, record):
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def read_jsonl(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


class Session:
    def __init__(self, directory):
        self.dir = Path(directory)
        self.frames_dir = self.dir / "frames"
        self.bytes_written = 0

    @classmethod
    def create(cls, base, name, meta):
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "session"
        directory = Path(base) / f"{date.today().isoformat()}_{slug}"
        suffix = 2
        while directory.exists():
            directory = Path(base) / f"{date.today().isoformat()}_{slug}-{suffix}"
            suffix += 1
        session = cls(directory)
        session.frames_dir.mkdir(parents=True)
        session.update(name=name, **meta)
        return session

    def update(self, **fields):
        path = self.dir / "session.json"
        meta = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        meta.update(fields)
        path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def add_frame(self, index, image, record):
        name = f"{index:06d}.png"
        self.bytes_written += write_png(self.frames_dir / name, image)
        append_jsonl(self.dir / "frames.jsonl", {"i": index, "file": name, **record})
