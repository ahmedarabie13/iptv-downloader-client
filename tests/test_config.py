"""Tests for configuration loading and overrides."""

from pathlib import Path

import pytest

from iptv_downloader.config import ConfigError, load_config

CONFIG = """
[server]
url = "http://example.com:8080/"
username = "user"
password = "secret"
"""


@pytest.fixture(autouse=True)
def _clear_env(monkeypatch):
    for name in ("IPTV_URL", "IPTV_USERNAME", "IPTV_PASSWORD", "IPTV_CONFIG"):
        monkeypatch.delenv(name, raising=False)


def test_loads_toml_file(tmp_path: Path):
    path = tmp_path / "config.toml"
    path.write_text(CONFIG, encoding="utf-8")
    config = load_config(path)
    assert config.base_url == "http://example.com:8080"
    assert config.username == "user"
    assert config.password == "secret"
    assert config.masked_password.endswith("t")
    assert "secret" not in config.masked_password


def test_environment_overrides_file(tmp_path: Path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("IPTV_USERNAME", "env-user")
    monkeypatch.setenv("IPTV_PASSWORD", "env-pass")
    config = load_config(path)
    assert config.username == "env-user"
    assert config.password == "env-pass"
    assert config.url == "http://example.com:8080/"


def test_missing_values_raise(tmp_path: Path):
    path = tmp_path / "config.toml"
    path.write_text("[server]\nurl = \"http://example.com\"\n", encoding="utf-8")
    with pytest.raises(ConfigError) as excinfo:
        load_config(path)
    assert "username" in str(excinfo.value)
    assert "password" in str(excinfo.value)


def test_invalid_toml_raises(tmp_path: Path):
    path = tmp_path / "config.toml"
    path.write_text("[server\nurl = 1", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
