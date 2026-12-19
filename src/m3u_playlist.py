"""Read and number M3U channels without accessing the database or provider."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass


@dataclass
class Entry:
    id: int
    name: str
    group: str
    url: str
    raw: list[str]
    tvg_id: str = ""
    tvg_name: str = ""
    tvg_logo: str = ""
    tvg_chno: str = ""
    attrs: dict[str, str] | None = None
    is_sports_generated: bool = False


def legacy_channel_key(channel: dict) -> str:
    """Return the pre-v21.9 manual identity used by existing databases."""
    return str(channel.get("url", "") or "").strip()


def channel_key(channel: dict) -> str:
    """Return a stable manual-channel identity that is independent of sports rows.

    Older releases keyed manual selections only by stream URL. That collapses
    distinct provider rows which happen to share a stream and makes a saved
    manual channel vulnerable to being resolved as another row after refresh.
    Manual rows now have their own namespace and include provider metadata in
    the identity. Generated sports rows are never passed through this key.
    """
    existing = str(channel.get("key", "") or "").strip()
    if existing.startswith("manual:"):
        return existing
    parts = [
        legacy_channel_key(channel),
        str(channel.get("tvg_id", "") or "").strip(),
        str(channel.get("tvg_chno", "") or "").strip(),
        str(channel.get("name", "") or "").strip(),
        str(channel.get("group", "") or "").strip(),
    ]
    if not any(parts):
        return ""
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:32]
    return f"manual:{digest}"


def parse_extinf_attributes(line: str) -> dict[str, str]:
    return {
        key: value
        for key, value in re.findall(r'([A-Za-z0-9_-]+)="([^"]*)"', line)
    }


def rewrite_extinf_attr(line: str, key: str, value: str) -> str:
    if not line.startswith("#EXTINF"):
        return line
    escaped = str(value).replace('"', "'")
    if re.search(rf'{re.escape(key)}="[^"]*"', line):
        return re.sub(rf'{re.escape(key)}="[^"]*"', f'{key}="{escaped}"', line)
    if "," in line:
        left, right = line.rsplit(",", 1)
        return f'{left} {key}="{escaped}",{right}'
    return f'{line} {key}="{escaped}"'


def apply_channel_number(channel: dict, number: int) -> list[str]:
    raw = list(channel.get("raw", []))
    if not raw:
        return raw
    raw[0] = rewrite_extinf_attr(raw[0], "tvg-chno", str(number))
    return raw


def make_channel(index: int, name: str, attrs: dict[str, str], raw: list[str]) -> dict:
    """Build the same channel record for an M3U entry or an Xtream live stream."""
    entry = Entry(
        id=index,
        name=name,
        group=attrs.get("group-title", ""),
        url=raw[-1],
        raw=raw,
        tvg_id=attrs.get("tvg-id", ""),
        tvg_name=attrs.get("tvg-name", ""),
        tvg_logo=attrs.get("tvg-logo", ""),
        tvg_chno=attrs.get("tvg-chno", ""),
        attrs=attrs,
    )
    channel = vars(entry).copy()
    channel["key"] = channel_key(channel)
    return channel


def parse_m3u_text(text: str) -> list[dict]:
    """Keep each EXTINF header and its directives up to the first stream URL."""
    channels = []
    raw: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            # A new header supersedes an incomplete entry.
            raw = [line]
            continue
        if not raw:
            continue

        raw.append(line)
        if line.startswith("#"):
            continue

        header = raw[0]
        name = header.rsplit(",", 1)[1].strip() if "," in header else ""
        attrs = parse_extinf_attributes(header)
        channels.append(make_channel(len(channels), name or line, attrs, raw))
        raw = []
    return channels
