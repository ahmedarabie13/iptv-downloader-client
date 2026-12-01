"""Tests for filename and formatting helpers."""

from iptv_downloader.utils import human_size, safe_filename


def test_safe_filename_strips_unsafe_characters():
    cleaned = safe_filename('AC/DC: "Live?"')
    assert cleaned == "AC_DC_ _Live"
    assert "/" not in cleaned
    assert ":" not in cleaned
    assert '"' not in cleaned
    assert "?" not in cleaned


def test_safe_filename_falls_back_for_empty_names():
    assert safe_filename("///") == "stream"
    assert safe_filename("   ") == "stream"


def test_safe_filename_truncates():
    assert len(safe_filename("x" * 500)) == 120


def test_human_size():
    assert human_size(0) == "0 B"
    assert human_size(512) == "512 B"
    assert human_size(1536) == "1.5 KiB"
    assert human_size(5 * 1024**3) == "5.0 GiB"
