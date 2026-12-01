"""Tests for the Xtream Codes client, using a stub session."""

from __future__ import annotations

import json

import pytest

from iptv_downloader.config import Config
from iptv_downloader.models import Stream, StreamKind
from iptv_downloader.xtream import XtreamClient, XtreamError


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload
        self.text = json.dumps(payload)

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class FakeSession:
    """Routes ``player_api.php`` calls by their ``action`` parameter."""

    def __init__(self, routes: dict[str, object]):
        self.routes = routes
        self.calls: list[dict] = []
        self.headers: dict[str, str] = {}

    def get(self, url, params=None, timeout=None, **kwargs):  # noqa: ARG002
        params = params or {}
        self.calls.append(params)
        action = params.get("action", "auth")
        if action not in self.routes:
            raise AssertionError(f"unexpected action {action!r}")
        return FakeResponse(self.routes[action])


def make_client(routes: dict[str, object]) -> tuple[XtreamClient, FakeSession]:
    session = FakeSession(routes)
    config = Config(url="http://example.com:8080/", username="user", password="pass")
    return XtreamClient(config, session=session), session


def test_authenticate_returns_payload():
    client, session = make_client(
        {"auth": {"user_info": {"auth": 1, "status": "Active"}, "server_info": {"url": "x"}}}
    )
    payload = client.authenticate()
    assert payload["user_info"]["status"] == "Active"
    assert session.calls[0]["username"] == "user"
    assert session.calls[0]["password"] == "pass"


def test_authenticate_rejects_disabled_account():
    client, _ = make_client({"auth": {"user_info": {"auth": 0, "status": "Disabled"}}})
    with pytest.raises(XtreamError):
        client.authenticate()


def test_list_live_streams_attaches_category_names():
    client, _ = make_client(
        {
            "get_live_categories": [
                {"category_id": "1", "category_name": "News"},
                {"category_id": "2", "category_name": "Sports"},
            ],
            "get_live_streams": [
                {"stream_id": 101, "name": "News 24", "category_id": "1"},
                {"stream_id": 102, "name": "Sports 1", "category_id": "2"},
                {"stream_id": 103, "name": "No category"},
            ],
        }
    )
    streams = client.list_streams(StreamKind.LIVE)
    assert [(s.id, s.category_name) for s in streams] == [
        ("101", "News"),
        ("102", "Sports"),
        ("103", None),
    ]
    assert streams[0].label == "News 24 [News]"


def test_list_vod_streams_keeps_container_extension():
    client, _ = make_client(
        {
            "get_vod_categories": [],
            "get_vod_streams": [
                {"stream_id": 7, "name": "Movie", "container_extension": "mkv"}
            ],
        }
    )
    streams = client.list_streams(StreamKind.VOD)
    assert streams[0].extension == "mkv"
    assert client.stream_url(streams[0]) == "http://example.com:8080/movie/user/pass/7.mkv"


def test_stream_url_for_live_defaults_to_m3u8():
    client, _ = make_client({})
    stream = Stream(id="55", name="Channel", kind=StreamKind.LIVE)
    assert client.stream_url(stream) == "http://example.com:8080/live/user/pass/55.m3u8"


def test_series_has_no_direct_url():
    client, _ = make_client({})
    series = Stream(id="9", name="Show", kind=StreamKind.SERIES)
    with pytest.raises(XtreamError):
        client.stream_url(series)


def test_unexpected_payload_raises():
    client, _ = make_client({"get_live_categories": {"error": "nope"}})
    with pytest.raises(XtreamError):
        client.categories(StreamKind.LIVE)
