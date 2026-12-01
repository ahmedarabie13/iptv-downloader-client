# IPTV Downloader Client

A small, dependency-light CLI for browsing an IPTV account and downloading
content from **Xtream Codes** servers, plus tools for working with **M3U**
playlists and **HLS** streams.

> Use this software only with content you are entitled to access. Respect the
> terms of service of your provider and the laws of your jurisdiction.

## Features

- **Xtream Codes API client** — authenticate, list live channels, VOD titles
  and series, and build playable stream URLs.
- **Native HLS downloader** — parses master/media playlists, selects the
  highest-bandwidth variant, downloads segments concurrently and writes them in
  playback order. No external tools required for unencrypted streams.
- **ffmpeg integration** — automatic remux to MP4 when ffmpeg is installed, and
  an opt-in `--ffmpeg` mode for AES-128 encrypted or byte-range playlists.
- **M3U parsing and export** — read arbitrary playlists and export your lineup.
- **Predictable file names** — unsafe characters are sanitized, collisions are
  never overwritten unless you pass `--force`.
- **Machine friendly** — `--json` output for scripting, no interactive prompts.

## Requirements

- Python 3.10+
- [ffmpeg](https://ffmpeg.org/) *(optional, recommended)* — enables remuxing to
  MP4 and downloading encrypted streams. Install with `brew install ffmpeg`.

## Install

```bash
git clone https://github.com/ahmedarabie13/iptv-downloader-client.git
cd iptv-downloader-client

python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

The `iptvdl` command is now available inside the virtual environment. You can
also run it as a module: `python -m iptv_downloader`.

## Configuration

Create `~/.config/iptv-downloader/config.toml` (or pass `--config PATH`):

```toml
[server]
url = "http://example.com:8080"
username = "your-username"
password = "your-password"
```

Every value can be overridden with environment variables, which is handy for
temporary runs and CI:

| Variable        | Overrides       |
| --------------- | --------------- |
| `IPTV_URL`      | `server.url`      |
| `IPTV_USERNAME` | `server.username` |
| `IPTV_PASSWORD` | `server.password` |
| `IPTV_CONFIG`   | config file path  |

Check what the client resolved with:

```bash
iptvdl config
```

## Usage

### Verify the login

```bash
iptvdl whoami
```

### Browse the lineup

```bash
iptvdl list live                     # channels
iptvdl list vod --limit 20           # newest 20 VOD titles
iptvdl list live --category "Sports" # filter by category
iptvdl search "news"                 # search across all kinds
```

### Download

Download by stream id (the id is the first column of `list`/`search` output):

```bash
iptvdl download live:1234 -o ~/Downloads
iptvdl download vod:9876 -o movie.mp4
```

Download any direct or HLS URL:

```bash
iptvdl download "https://example.com/live/stream.m3u8" -o recording.mp4
iptvdl download "https://example.com/vod/movie.mkv" --workers 8
```

Useful flags:

| Flag            | Meaning                                                        |
| --------------- | -------------------------------------------------------------- |
| `-o, --output`  | Output file or directory (defaults to `./downloads`).          |
| `--workers N`   | Parallel segment downloads (default `4`).                       |
| `-f, --force`   | Overwrite an existing file.                                    |
| `--ffmpeg`      | Delegate to ffmpeg; required for AES-128/byte-range streams.    |
| `--no-progress` | Silence the progress line (it is hidden automatically when piped). |

### Export a playlist

```bash
iptvdl playlist lineup.m3u --kind live
```

## How it works

```
src/iptv_downloader/
├── cli.py         # argparse commands and output formatting
├── config.py      # TOML + environment configuration
├── downloader.py  # HLS parser/downloader and direct file download
├── m3u.py         # M3U parse/write
├── models.py      # Stream / PlaylistEntry dataclasses
├── utils.py       # filename sanitizing, sizes, progress
└── xtream.py      # Xtream Codes player_api.php client
```

The HLS downloader fetches the master playlist, picks the variant with the
highest `BANDWIDTH`, then downloads media segments with a small thread pool.
Segments are written in playlist order, so playback is correct even though
downloads finish out of order. If ffmpeg is available and the target ends in
`.mp4`/`.mkv`, the transport stream is remuxed without re-encoding.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

The test suite spins up a local HTTP server and exercises the downloader end to
end (variant selection, relative URLs, segment ordering, direct downloads), so
no network access is required.

## License

MIT — see [LICENSE](LICENSE).
