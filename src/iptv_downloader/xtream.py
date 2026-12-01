"""Minimal Xtream Codes API client.

The Xtream Codes player API is a single endpoint (``player_api.php``) that
returns JSON documents based on an ``action`` query parameter. Stream URLs are
not part of the API response and are built from the account credentials.
"""

from __future__ import annotations

from typing import Any

import requests

from .config import Config
from .models import Stream, StreamKind

API_PATH = "/player_api.php"


class XtreamError(RuntimeError):
    """Raised when the server rejects a request or returns an error payload."""


class XtreamClient:
    """Thin, typed wrapper around the Xtream Codes player API."""

    def __init__(
        self,
        config: Config,
        *,
        timeout: float = 30.0,
        session: requests.Session | None = None,
    ) -> None:
        self.config = config
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", "iptv-downloader-client/0.1")

    # -- plumbing ---------------------------------------------------------
    def _get(self, params: dict[str, Any] | None = None) -> Any:
        query = {
            "username": self.config.username,
            "password": self.config.password,
            **(params or {}),
        }
        try:
            response = self.session.get(
                f"{self.config.base_url}{API_PATH}",
                params=query,
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise XtreamError(f"Request failed: {exc}") from exc
        try:
            return response.json()
        except ValueError as exc:
            raise XtreamError(
                "Server did not return JSON; check the server URL (include the port if needed)"
            ) from exc

    def _get_list(self, action: str) -> list[dict[str, Any]]:
        payload = self._get({"action": action})
        if not isinstance(payload, list):
            raise XtreamError(
                f"Unexpected response for action {action!r}: {type(payload).__name__}"
            )
        return payload

    # -- account ----------------------------------------------------------
    def authenticate(self) -> dict[str, Any]:
        """Return the account payload and raise if the login is rejected."""
        payload = self._get()
        if not isinstance(payload, dict):
            raise XtreamError("Unexpected authentication response")
        user_info = payload.get("user_info", {})
        status = str(user_info.get("status", "")).lower()
        auth = str(user_info.get("auth", "1"))
        if auth == "0" or status in {"banned", "disabled"}:
            raise XtreamError("Authentication failed: check the username and password")
        return payload

    # -- categories -------------------------------------------------------
    def categories(self, kind: StreamKind) -> dict[str, str]:
        """Map category id to name for the given kind."""
        action = {
            StreamKind.LIVE: "get_live_categories",
            StreamKind.VOD: "get_vod_categories",
            StreamKind.SERIES: "get_series_categories",
        }[kind]
        return {
            str(item.get("category_id")): str(item.get("category_name", ""))
            for item in self._get_list(action)
        }

    # -- streams ----------------------------------------------------------
    def list_streams(self, kind: StreamKind, *, with_categories: bool = True) -> list[Stream]:
        """List live channels, VOD titles or series for the account."""
        action = {
            StreamKind.LIVE: "get_live_streams",
            StreamKind.VOD: "get_vod_streams",
            StreamKind.SERIES: "get_series",
        }[kind]
        categories = self.categories(kind) if with_categories else {}
        streams: list[Stream] = []
        for item in self._get_list(action):
            if kind is StreamKind.SERIES:
                stream_id = item.get("series_id")
                extension = None
            else:
                stream_id = item.get("stream_id")
                extension = item.get("container_extension")
            if stream_id is None:
                continue
            category_id = (
                str(item.get("category_id")) if item.get("category_id") is not None else None
            )
            stream = Stream(
                id=str(stream_id),
                name=str(item.get("name", f"{kind.value}-{stream_id}")),
                kind=kind,
                category_id=category_id,
                category_name=categories.get(category_id or ""),
                extension=extension,
                icon=item.get("stream_icon") or item.get("cover"),
            )
            streams.append(stream)
        return streams

    # -- stream urls ------------------------------------------------------
    def stream_url(self, stream: Stream) -> str:
        """Build the playable URL for a live or VOD stream."""
        base = self.config.base_url
        credentials = f"{self.config.username}/{self.config.password}"
        if stream.kind is StreamKind.LIVE:
            extension = stream.extension or "m3u8"
            return f"{base}/live/{credentials}/{stream.id}.{extension}"
        if stream.kind is StreamKind.VOD:
            extension = stream.extension or "mp4"
            return f"{base}/movie/{credentials}/{stream.id}.{extension}"
        raise XtreamError(
            "Series are containers; download individual episodes from get_series_info instead"
        )
