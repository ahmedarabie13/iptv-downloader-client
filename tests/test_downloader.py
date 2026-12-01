"""Tests for HLS parsing and downloading, using a local HTTP server."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from iptv_downloader.downloader import (
    DownloadError,
    download_stream,
    is_master_playlist,
    playlist_segments,
    requires_key,
    select_variant,
)

MASTER = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=200000,RESOLUTION=640x360
low/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=1280x720
high/index.m3u8
"""

MEDIA = """#EXTM3U
#EXT-X-TARGETDURATION:4
#EXTINF:4.0,
seg1.ts
#EXTINF:4.0,
seg2.ts
#EXT-X-ENDLIST
"""


class _Handler(BaseHTTPRequestHandler):
    routes: dict[str, bytes] = {}

    def do_GET(self):  # noqa: N802 - http.server API
        body = self.routes.get(self.path)
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # silence test output
        return


@pytest.fixture
def server_url():
    routes = {
        "/master.m3u8": MASTER.encode(),
        "/low/index.m3u8": b"#EXTM3U\n#EXTINF:4.0,\nlow1.ts\n",
        "/high/index.m3u8": MEDIA.encode(),
        "/high/seg1.ts": b"AAA",
        "/high/seg2.ts": b"BBB",
        "/low/low1.ts": b"low",
        "/direct.bin": b"direct-bytes",
    }
    handler = type("Handler", (_Handler,), {"routes": routes})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


def test_select_variant_prefers_highest_bandwidth():
    assert select_variant(MASTER, "http://host/master.m3u8") == "http://host/high/index.m3u8"


def test_select_variant_requires_variants():
    with pytest.raises(DownloadError):
        select_variant("#EXTM3U\n", "http://host/master.m3u8")


def test_playlist_segments_resolve_relative_urls():
    segments = playlist_segments(MEDIA, "http://host/high/index.m3u8")
    assert segments == ["http://host/high/seg1.ts", "http://host/high/seg2.ts"]


def test_master_and_key_detection():
    assert is_master_playlist(MASTER)
    assert not is_master_playlist(MEDIA)
    assert not requires_key(MEDIA)
    assert requires_key('#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n')
    assert not requires_key("#EXTM3U\n#EXT-X-KEY:METHOD=NONE\n")


def test_download_hls_concatenates_segments_in_order(server_url, tmp_path: Path):
    target = tmp_path / "out.ts"
    result = download_stream(f"{server_url}/master.m3u8", target, progress=False)
    assert result == target
    assert result.read_bytes() == b"AAABBB"


def test_download_direct_file(server_url, tmp_path: Path):
    target = tmp_path / "direct.bin"
    result = download_stream(f"{server_url}/direct.bin", target, progress=False)
    assert result.read_bytes() == b"direct-bytes"


def test_existing_file_is_not_overwritten(server_url, tmp_path: Path):
    target = tmp_path / "out.ts"
    target.write_bytes(b"keep")
    with pytest.raises(DownloadError):
        download_stream(f"{server_url}/master.m3u8", target, progress=False)
    assert target.read_bytes() == b"keep"
