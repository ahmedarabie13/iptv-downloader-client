"""Downloading direct files and HLS streams.

HLS (``.m3u8``) streams are downloaded natively: the client picks the highest
bandwidth variant, fetches media segments concurrently and writes them in
playlist order. When ``ffmpeg`` is available the result is remuxed to the
requested container; otherwise the raw transport stream is kept.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin

import requests

from .utils import Progress

DEFAULT_WORKERS = 4
DEFAULT_TIMEOUT = 30.0
CHUNK_SIZE = 1 << 15
SEGMENT_ATTEMPTS = 3


class DownloadError(RuntimeError):
    """Raised when a stream cannot be downloaded."""


class UnsupportedStream(DownloadError):
    """Raised when a stream needs a feature this client does not implement."""


def ffmpeg_path() -> str | None:
    """Return the ffmpeg executable path, or ``None`` when it is not installed."""
    return shutil.which("ffmpeg")


def is_hls(url: str) -> bool:
    """Best-effort detection of HLS manifests from the URL."""
    return ".m3u8" in url.lower()


def _fetch_text(session: requests.Session, url: str, timeout: float) -> str:
    try:
        response = session.get(url, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise DownloadError(f"Failed to fetch playlist {url}: {exc}") from exc
    return response.text


def _playlist_lines(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def is_master_playlist(text: str) -> bool:
    """Whether ``text`` is a master playlist (contains variant streams)."""
    return "#EXT-X-STREAM-INF" in text


def select_variant(master_text: str, master_url: str) -> str:
    """Pick the absolute URL of the highest bandwidth variant."""
    best_url: str | None = None
    best_bandwidth = -1
    lines = master_text.splitlines()
    for index, line in enumerate(lines):
        if not line.startswith("#EXT-X-STREAM-INF"):
            continue
        bandwidth = 0
        for part in line.partition(":")[2].split(","):
            key, _, value = part.partition("=")
            if key.strip() == "BANDWIDTH":
                try:
                    bandwidth = int(value)
                except ValueError:
                    bandwidth = 0
        for following in lines[index + 1 :]:
            following = following.strip()
            if not following or following.startswith("#"):
                continue
            if bandwidth > best_bandwidth:
                best_url, best_bandwidth = urljoin(master_url, following), bandwidth
            break
    if best_url is None:
        raise DownloadError("Master playlist contains no variant streams")
    return best_url


def playlist_segments(media_text: str, media_url: str) -> list[str]:
    """Return absolute segment URLs in playback order."""
    return [urljoin(media_url, line) for line in _playlist_lines(media_text)]


def requires_key(media_text: str) -> bool:
    """Whether the media playlist declares an encryption key."""
    return any(
        line.startswith("#EXT-X-KEY") and "METHOD=NONE" not in line
        for line in media_text.splitlines()
    )


def _finalize(raw: Path, destination: Path, *, remux: bool) -> Path:
    """Move the downloaded transport stream into place, remuxing when possible."""
    ffmpeg = ffmpeg_path()
    wants_container = destination.suffix.lower() in {".mp4", ".mkv", ".m4v", ".mov"}
    if remux and ffmpeg and wants_container:
        command = [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(raw),
            "-c",
            "copy",
            str(destination),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode == 0 and destination.exists():
            return destination
        raise DownloadError(f"ffmpeg failed to remux the stream: {result.stderr.strip()}")
    if destination.suffix.lower() != raw.suffix:
        destination = destination.with_suffix(raw.suffix)
    shutil.move(str(raw), destination)
    return destination


class HlsDownloader:
    """Download an HLS stream to a single file."""

    def __init__(
        self,
        session: requests.Session,
        *,
        workers: int = DEFAULT_WORKERS,
        timeout: float = DEFAULT_TIMEOUT,
        progress: Progress | None = None,
    ) -> None:
        self.session = session
        self.workers = max(1, workers)
        self.timeout = timeout
        self.progress = progress

    def download(self, url: str, destination: Path, *, remux: bool = True) -> Path:
        playlist = _fetch_text(self.session, url, self.timeout)
        if is_master_playlist(playlist):
            url = select_variant(playlist, url)
            playlist = _fetch_text(self.session, url, self.timeout)
        if requires_key(playlist):
            raise UnsupportedStream(
                "This stream is AES-128 encrypted and needs ffmpeg; retry with --ffmpeg"
            )
        if "#EXT-X-BYTERANGE" in playlist:
            raise UnsupportedStream(
                "Byte-range playlists need ffmpeg; retry with --ffmpeg"
            )
        segments = playlist_segments(playlist, url)
        if not segments:
            raise DownloadError("Media playlist contains no segments")

        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent) as tmp_dir:
            raw = Path(tmp_dir) / "stream.ts"
            self._download_segments(segments, raw)
            return _finalize(raw, destination, remux=remux)

    def _download_segments(self, segments: list[str], target: Path) -> None:
        if self.progress:
            self.progress.total = len(segments)
        with target.open("wb") as out, ThreadPoolExecutor(max_workers=self.workers) as pool:
            futures = [pool.submit(self._fetch_segment, segment) for segment in segments]
            for future in futures:
                out.write(future.result())
                if self.progress:
                    self.progress.advance()

    def _fetch_segment(self, url: str) -> bytes:
        last_error: Exception | None = None
        for _ in range(SEGMENT_ATTEMPTS):
            try:
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()
                return response.content
            except requests.RequestException as exc:
                last_error = exc
        raise DownloadError(f"Failed to fetch segment {url}: {last_error}")


def _download_file(
    session: requests.Session,
    url: str,
    destination: Path,
    *,
    timeout: float,
    progress: Progress | None,
) -> Path:
    try:
        with session.get(url, stream=True, timeout=timeout) as response:
            response.raise_for_status()
            total = int(response.headers.get("Content-Length") or 0) or None
            if progress:
                progress.total = total
            with destination.open("wb") as fh:
                for chunk in response.iter_content(CHUNK_SIZE):
                    if not chunk:
                        continue
                    fh.write(chunk)
                    if progress:
                        progress.advance(len(chunk))
    except requests.RequestException as exc:
        destination.unlink(missing_ok=True)
        raise DownloadError(f"Download failed: {exc}") from exc
    return destination


def download_stream(
    url: str,
    destination: Path | str,
    *,
    workers: int = DEFAULT_WORKERS,
    overwrite: bool = False,
    remux: bool = True,
    session: requests.Session | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    progress: bool = True,
) -> Path:
    """Download ``url`` (direct file or HLS playlist) to ``destination``."""
    target = Path(destination).expanduser()
    if target.exists() and not overwrite:
        raise DownloadError(f"{target} already exists (pass force=True to overwrite)")
    session = session or requests.Session()

    if is_hls(url):
        reporter = Progress("segments") if progress else None
        try:
            return HlsDownloader(
                session, workers=workers, timeout=timeout, progress=reporter
            ).download(url, target, remux=remux)
        finally:
            if reporter:
                reporter.close()

    target.parent.mkdir(parents=True, exist_ok=True)
    reporter = Progress("download") if progress else None
    try:
        return _download_file(session, url, target, timeout=timeout, progress=reporter)
    finally:
        if reporter:
            reporter.close()


def download_with_ffmpeg(url: str, destination: Path | str, *, timeout: float = 120.0) -> Path:
    """Delegate the download to ffmpeg (handles encryption and byte ranges)."""
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        raise UnsupportedStream("ffmpeg is not installed; install it with `brew install ffmpeg`")
    target = Path(destination).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    command = [ffmpeg, "-y", "-loglevel", "error", "-i", url, "-c", "copy", str(target)]
    result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=timeout)
    if result.returncode != 0 or not target.exists():
        raise DownloadError(f"ffmpeg failed: {result.stderr.strip()}")
    return target
