"""Parsing and writing M3U/M3U8 playlists."""

from __future__ import annotations

import re
from collections.abc import Iterable

from .models import PlaylistEntry

_ATTRIBUTE_RE = re.compile(r'([\w-]+)="([^"]*)"')
_EXTINF_PREFIX = "#EXTINF:"


def parse_m3u(text: str) -> list[PlaylistEntry]:
    """Parse an M3U playlist into entries.

    Handles BOM-prefixed files, comments, blank lines, attribute pairs such as
    ``tvg-id="..."`` and bare URL lists without ``#EXTINF`` metadata.
    """
    entries: list[PlaylistEntry] = []
    pending: tuple[str, dict[str, str]] | None = None

    for raw in text.splitlines():
        line = raw.strip().lstrip("\ufeff")
        if not line:
            continue
        if line.startswith(_EXTINF_PREFIX):
            attributes = dict(_ATTRIBUTE_RE.findall(line))
            name = line.rsplit(",", 1)[-1].strip() if "," in line else ""
            pending = (name or attributes.get("tvg-name", ""), attributes)
        elif line.startswith("#"):
            continue
        elif pending is None:
            entries.append(PlaylistEntry(name=line.rsplit("/", 1)[-1], url=line))
        else:
            name, attributes = pending
            entries.append(PlaylistEntry(name=name, url=line, attributes=attributes))
            pending = None

    return entries


def write_m3u(entries: Iterable[PlaylistEntry], *, epg_url: str | None = None) -> str:
    """Serialize entries to an extended M3U playlist."""
    header = "#EXTM3U" + (f' x-tvg-url="{epg_url}"' if epg_url else "")
    lines = [header]
    for entry in entries:
        attributes = " ".join(f'{key}="{value}"' for key, value in entry.attributes.items())
        suffix = f" {attributes}" if attributes else ""
        lines.append(f"#EXTINF:-1{suffix},{entry.name}")
        lines.append(entry.url)
    return "\n".join(lines) + "\n"
