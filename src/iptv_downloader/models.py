"""Data models shared across the client."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class StreamKind(str, Enum):
    """Kinds of content exposed by an Xtream Codes server."""

    LIVE = "live"
    VOD = "vod"
    SERIES = "series"

    @classmethod
    def parse(cls, value: str) -> StreamKind:
        """Parse a user supplied kind such as ``live`` or ``VOD``."""
        try:
            return cls(value.strip().lower())
        except ValueError as exc:
            choices = ", ".join(k.value for k in cls)
            raise ValueError(f"Unknown kind {value!r}; expected one of: {choices}") from exc


@dataclass(frozen=True, slots=True)
class Stream:
    """A single playable stream or series entry."""

    id: str
    name: str
    kind: StreamKind
    category_id: str | None = None
    category_name: str | None = None
    extension: str | None = None
    icon: str | None = None
    url: str | None = None

    @property
    def label(self) -> str:
        """Human readable name including the category when known."""
        if self.category_name:
            return f"{self.name} [{self.category_name}]"
        return self.name


@dataclass(frozen=True, slots=True)
class PlaylistEntry:
    """An entry parsed from an M3U/M3U8 playlist."""

    name: str
    url: str
    attributes: dict[str, str] = field(default_factory=dict)
