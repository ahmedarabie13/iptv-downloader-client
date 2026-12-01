"""Tests for M3U parsing and writing."""

from iptv_downloader.m3u import parse_m3u, write_m3u

SAMPLE = """\ufeff#EXTM3U x-tvg-url="http://example.com/epg.xml"
#EXTINF:-1 tvg-id="bbcone.uk" tvg-name="BBC One" tvg-logo="http://example.com/1.png" \
group-title="UK",BBC One HD
http://example.com/live/1.m3u8
# a comment line
#EXTINF:-1 tvg-id="bbctwo.uk" group-title="UK",BBC Two
http://example.com/live/2.m3u8
"""


def test_parse_extinf_attributes_and_names():
    entries = parse_m3u(SAMPLE)
    assert [entry.name for entry in entries] == ["BBC One HD", "BBC Two"]
    assert entries[0].attributes["tvg-id"] == "bbcone.uk"
    assert entries[0].attributes["group-title"] == "UK"
    assert entries[0].url == "http://example.com/live/1.m3u8"
    assert entries[1].attributes["tvg-id"] == "bbctwo.uk"


def test_parse_bare_url_list():
    entries = parse_m3u("http://a/one.m3u8\nhttp://a/two.ts\n")
    assert [(e.name, e.url) for e in entries] == [
        ("one.m3u8", "http://a/one.m3u8"),
        ("two.ts", "http://a/two.ts"),
    ]


def test_parse_ignores_orphan_comments_and_blank_lines():
    assert parse_m3u("\n\n#EXTM3U\n#EXTGRP:news\n\n") == []


def test_write_round_trip_preserves_metadata():
    original = parse_m3u(SAMPLE)
    reparsed = parse_m3u(write_m3u(original, epg_url="http://example.com/epg.xml"))
    assert [e.name for e in reparsed] == [e.name for e in original]
    assert [e.url for e in reparsed] == [e.url for e in original]
    assert reparsed[0].attributes["tvg-name"] == "BBC One"
    assert reparsed[0].attributes["group-title"] == "UK"
