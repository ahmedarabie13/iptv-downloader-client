"""Configuration discovery and loading.

The client reads credentials from a TOML file (default
``~/.config/iptv-downloader/config.toml``) and allows environment variables to
override individual values, which is convenient for CI and one-off runs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - exercised on 3.10 only
    import tomli as tomllib  # type: ignore[no-redef]

APP_NAME = "iptv-downloader"

DEFAULT_CONFIG_PATH = Path(
    os.environ.get("IPTV_CONFIG")
    or Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_NAME / "config.toml"
)


class ConfigError(RuntimeError):
    """Raised when the configuration is missing or invalid."""


@dataclass(frozen=True)
class Config:
    """Resolved connection settings for an Xtream Codes server."""

    url: str
    username: str
    password: str

    @property
    def base_url(self) -> str:
        """Server URL without a trailing slash."""
        return self.url.rstrip("/")

    @property
    def masked_password(self) -> str:
        """Password with all but the last character hidden."""
        if not self.password:
            return ""
        return "*" * max(len(self.password) - 1, 0) + self.password[-1]


def load_config(path: Path | str | None = None) -> Config:
    """Load configuration from ``path`` with environment overrides applied."""
    config_path = Path(path).expanduser() if path else DEFAULT_CONFIG_PATH
    data: dict = {}
    if config_path.exists():
        with config_path.open("rb") as fh:
            try:
                data = tomllib.load(fh)
            except tomllib.TOMLDecodeError as exc:
                raise ConfigError(f"Invalid TOML in {config_path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError(f"Unexpected content in {config_path}")

    server = data.get("server", {}) if isinstance(data.get("server", {}), dict) else {}
    url = os.environ.get("IPTV_URL") or server.get("url")
    username = os.environ.get("IPTV_USERNAME") or server.get("username")
    password = os.environ.get("IPTV_PASSWORD") or server.get("password")

    missing = [
        name
        for name, value in (("url", url), ("username", username), ("password", password))
        if not value
    ]
    if missing:
        raise ConfigError(
            "Missing "
            + ", ".join(missing)
            + f". Set them under [server] in {config_path} or via "
            "IPTV_URL / IPTV_USERNAME / IPTV_PASSWORD."
        )

    return Config(url=str(url), username=str(username), password=str(password))
