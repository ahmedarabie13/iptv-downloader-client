"""IPTV downloader client package."""

from .config import Config, ConfigError, load_config
from .downloader import DownloadError, UnsupportedStream, download_stream, ffmpeg_path
from .models import PlaylistEntry, Stream, StreamKind
from .xtream import XtreamClient, XtreamError

__version__ = "0.1.0"

__all__ = [
    "Config",
    "ConfigError",
    "DownloadError",
    "PlaylistEntry",
    "Stream",
    "StreamKind",
    "UnsupportedStream",
    "XtreamClient",
    "XtreamError",
    "__version__",
    "download_stream",
    "ffmpeg_path",
    "load_config",
]
