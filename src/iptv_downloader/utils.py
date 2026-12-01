"""Small helpers used by the CLI and the downloader."""

from __future__ import annotations

import re
import sys

_UNSAFE = re.compile(r"[^A-Za-z0-9._ -]+")
_SPACES = re.compile(r"\s+")

_SIZE_UNITS = ("B", "KiB", "MiB", "GiB", "TiB")


def safe_filename(name: str, *, max_length: int = 120, default: str = "stream") -> str:
    """Turn an arbitrary stream name into a portable file name stem."""
    cleaned = _UNSAFE.sub("_", name).strip(" ._")
    cleaned = _SPACES.sub(" ", cleaned)
    if not cleaned:
        cleaned = default
    return cleaned[:max_length].rstrip(" ._") or default


def human_size(num_bytes: float) -> str:
    """Render a byte count using binary units."""
    size = float(num_bytes)
    for unit in _SIZE_UNITS:
        if size < 1024 or unit == _SIZE_UNITS[-1]:
            return f"{int(size)} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"


class Progress:
    """Minimal single-line progress reporter that only renders on a TTY."""

    def __init__(self, label: str, total: int | None = None, *, enabled: bool | None = None):
        self.label = label
        self.total = total
        self.done = 0
        self.enabled = sys.stderr.isatty() if enabled is None else enabled

    def advance(self, n: int = 1) -> None:
        self.done += n
        if not self.enabled:
            return
        if self.total:
            sys.stderr.write(f"\r{self.label}: {self.done}/{self.total}")
        else:
            sys.stderr.write(f"\r{self.label}: {self.done}")
        sys.stderr.flush()

    def close(self) -> None:
        if self.enabled and self.done:
            sys.stderr.write("\n")
            sys.stderr.flush()
