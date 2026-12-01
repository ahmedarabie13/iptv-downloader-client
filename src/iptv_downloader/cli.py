"""Command line interface for the IPTV downloader client."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import __version__
from .config import DEFAULT_CONFIG_PATH, ConfigError, load_config
from .downloader import (
    DownloadError,
    UnsupportedStream,
    download_stream,
    download_with_ffmpeg,
    ffmpeg_path,
)
from .m3u import write_m3u
from .models import PlaylistEntry, Stream, StreamKind
from .utils import human_size, safe_filename
from .xtream import XtreamClient, XtreamError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="iptvdl",
        description="Browse and download IPTV content from Xtream Codes servers.",
    )
    parser.add_argument("-c", "--config", type=Path, default=None, help="path to config.toml")
    parser.add_argument("--json", action="store_true", help="print machine readable JSON")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("whoami", help="verify the login and show account details")
    subparsers.add_parser("config", help="show the resolved configuration")

    list_parser = subparsers.add_parser("list", help="list live channels, VOD titles or series")
    list_parser.add_argument("kind", type=StreamKind.parse, metavar="{live,vod,series}")
    list_parser.add_argument("--category", help="only show this category name (case insensitive)")
    list_parser.add_argument("--limit", type=int, default=None, help="maximum number of rows")

    search_parser = subparsers.add_parser("search", help="search stream names")
    search_parser.add_argument("query")
    search_parser.add_argument(
        "--kind",
        type=StreamKind.parse,
        metavar="{live,vod,series}",
        default=None,
        help="restrict the search to one kind",
    )
    search_parser.add_argument("--limit", type=int, default=25)

    download_parser = subparsers.add_parser("download", help="download a stream by URL or id")
    download_parser.add_argument("target", help="http(s) URL, live:ID or vod:ID")
    download_parser.add_argument(
        "-o", "--output", type=Path, default=None, help="file or directory"
    )
    download_parser.add_argument(
        "--workers", type=int, default=4, help="parallel segment downloads"
    )
    download_parser.add_argument(
        "-f", "--force", action="store_true", help="overwrite existing files"
    )
    download_parser.add_argument(
        "--ffmpeg", action="store_true", help="delegate to ffmpeg (encrypted or byte-range streams)"
    )
    download_parser.add_argument(
        "--no-progress", action="store_true", help="disable progress output"
    )

    playlist_parser = subparsers.add_parser("playlist", help="export the account lineup as M3U")
    playlist_parser.add_argument("output", type=Path)
    playlist_parser.add_argument(
        "--kind", type=StreamKind.parse, metavar="{live,vod,series}", default=StreamKind.LIVE
    )

    return parser


def _client(args: argparse.Namespace) -> XtreamClient:
    return XtreamClient(load_config(args.config))


def _print_streams(streams: list[Stream], *, as_json: bool) -> None:
    if as_json:
        payload = [
            {
                "id": stream.id,
                "name": stream.name,
                "kind": stream.kind.value,
                "category": stream.category_name,
                "extension": stream.extension,
            }
            for stream in streams
        ]
        print(json.dumps(payload, indent=2))
        return
    if not streams:
        print("No streams found.")
        return
    width = min(max((len(stream.name) for stream in streams), default=10), 60)
    for stream in streams:
        category = stream.category_name or "-"
        print(f"{stream.id:>10}  {stream.name[:width]:<{width}}  {category}")


def _find_stream(client: XtreamClient, kind: StreamKind, stream_id: str) -> Stream:
    for stream in client.list_streams(kind):
        if stream.id == stream_id:
            return stream
    raise XtreamError(f"{kind.value} stream {stream_id!r} not found on this server")


def _target_from_url(url: str) -> tuple[str, str, str]:
    suffix = Path(unquote(urlparse(url).path)).suffix or ".mp4"
    name = safe_filename(Path(unquote(urlparse(url).path)).stem or "stream")
    return url, name, suffix


def _resolve_target(
    client: XtreamClient | None, target: str
) -> tuple[str, str, str]:
    """Return ``(url, name, suffix)`` for a CLI target."""
    if target.lower().startswith(("http://", "https://")):
        return _target_from_url(target)

    prefix, _, identifier = target.partition(":")
    if prefix not in {"live", "vod"} or not identifier:
        raise XtreamError("Target must be an http(s) URL, live:ID or vod:ID")
    if client is None:
        raise XtreamError("Server credentials are required to resolve stream ids")
    kind = StreamKind(prefix)
    stream = _find_stream(client, kind, identifier)
    url = client.stream_url(stream)
    suffix = (
        f".{stream.extension}"
        if stream.extension
        else (".m3u8" if kind is StreamKind.LIVE else ".mp4")
    )
    return url, safe_filename(stream.name), suffix


def _command_whoami(args: argparse.Namespace) -> int:
    client = _client(args)
    payload = client.authenticate()
    user_info = payload.get("user_info", {})
    server_info = payload.get("server_info", {})
    if args.json:
        print(json.dumps({"user_info": user_info, "server_info": server_info}, indent=2))
        return 0
    print(f"Server:   {server_info.get('url') or load_config(args.config).base_url}")
    print(f"User:     {user_info.get('username', '-')}")
    print(f"Status:   {user_info.get('status', '-')}")
    print(f"Expires:  {user_info.get('exp_date') or 'unlimited'}")
    print(f"Max conn: {user_info.get('max_connections', '-')}")
    return 0


def _command_config(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    if args.json:
        print(
            json.dumps(
                {"url": config.base_url, "username": config.username, "password": "***"},
                indent=2,
            )
        )
        return 0
    print(f"Config file: {args.config or DEFAULT_CONFIG_PATH}")
    print(f"Server:      {config.base_url}")
    print(f"Username:    {config.username}")
    print(f"Password:    {config.masked_password}")
    return 0


def _command_list(args: argparse.Namespace) -> int:
    client = _client(args)
    streams = client.list_streams(args.kind)
    if args.category:
        wanted = args.category.casefold()
        streams = [s for s in streams if (s.category_name or "").casefold() == wanted]
    if args.limit is not None:
        streams = streams[: args.limit]
    _print_streams(streams, as_json=args.json)
    return 0


def _command_search(args: argparse.Namespace) -> int:
    client = _client(args)
    kinds = [args.kind] if args.kind else list(StreamKind)
    query = args.query.casefold()
    matches: list[Stream] = []
    for kind in kinds:
        try:
            streams = client.list_streams(kind)
        except XtreamError:
            if args.kind:
                raise
            continue
        matches.extend(s for s in streams if query in s.name.casefold())
    _print_streams(matches[: args.limit], as_json=args.json)
    return 0


def _command_download(args: argparse.Namespace) -> int:
    client = None
    if not args.target.lower().startswith(("http://", "https://")):
        client = _client(args)
    url, name, suffix = _resolve_target(client, args.target)
    if suffix.lower() == ".m3u8":
        suffix = ".mp4" if ffmpeg_path() else ".ts"

    if args.output is None:
        destination = Path.cwd() / "downloads" / f"{name}{suffix}"
    elif args.output.is_dir():
        destination = args.output / f"{name}{suffix}"
    elif args.output.suffix:
        destination = args.output
    else:
        destination = args.output.with_suffix(suffix)

    if destination.exists() and not args.force:
        print(f"Refusing to overwrite {destination} (use --force)", file=sys.stderr)
        return 1

    try:
        if args.ffmpeg:
            final = download_with_ffmpeg(url, destination)
        else:
            final = download_stream(
                url,
                destination,
                workers=args.workers,
                overwrite=args.force,
                progress=not args.no_progress,
            )
    except UnsupportedStream as exc:
        print(f"Cannot download: {exc}", file=sys.stderr)
        return 2
    except DownloadError as exc:
        print(f"Download failed: {exc}", file=sys.stderr)
        return 1

    print(f"Saved {final} ({human_size(final.stat().st_size)})")
    return 0


def _command_playlist(args: argparse.Namespace) -> int:
    client = _client(args)
    streams = client.list_streams(args.kind)
    entries = []
    for stream in streams:
        try:
            url = client.stream_url(stream)
        except XtreamError:
            continue
        entries.append(
            PlaylistEntry(
                name=stream.label,
                url=url,
                attributes={
                    "tvg-id": stream.id,
                    "tvg-name": stream.name,
                    **({"tvg-logo": stream.icon} if stream.icon else {}),
                    **({"group-title": stream.category_name} if stream.category_name else {}),
                },
            )
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(write_m3u(entries), encoding="utf-8")
    print(f"Wrote {len(entries)} entries to {args.output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "whoami": _command_whoami,
        "config": _command_config,
        "list": _command_list,
        "search": _command_search,
        "download": _command_download,
        "playlist": _command_playlist,
    }
    try:
        return handlers[args.command](args)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    except (XtreamError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
