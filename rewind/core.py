"""Playlist parsing and archive rules. No GUI or third-party dependencies."""

from __future__ import annotations

import hashlib
import html
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc


@dataclass
class Source:
    kind: str = "m3u"
    address: str = ""
    username: str = ""
    password: str = ""
    epg: str = ""
    default_days: int = 3
    timezone: str = "UTC"
    max_connections: int | None = None

    @property
    def key(self) -> str:
        identity = f"{self.kind}\0{self.address}\0{self.username}"
        return hashlib.sha256(identity.encode()).hexdigest()[:24]


@dataclass
class Channel:
    key: str
    name: str
    url: str
    epg_id: str = ""
    group: str = "All channels"
    mode: str = ""
    days: int | None = None
    template: str = ""
    stream_id: str = ""
    demo: bool = False
    logo_url: str = ""

    @property
    def catchup(self) -> bool:
        return self.mode in {"xtream", "xc", "flussonic", "append", "default", "shift"} and (
            self.mode in {"xtream", "xc", "flussonic"} or bool(self.template)
        ) and self.days != 0

    def archive_days(self, fallback: int = 3) -> int:
        return self.days if self.days is not None else fallback


@dataclass
class Programme:
    channel: str
    title: str
    start: datetime
    end: datetime
    description: str = ""


def http_url(value: str) -> str:
    value = value.strip()
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("Enter a complete http:// or https:// address.")
    return value


def image_url(value, base_url="") -> str:
    """Normalize provider artwork without adding any account credentials."""
    if isinstance(value, (list, tuple)):
        return next((url for item in value if (url := image_url(item, base_url))), "")
    if not isinstance(value, str):
        return ""
    value = html.unescape(value).strip()
    if not value or value.lower() in {"null", "none", "n/a"}:
        return ""
    try:
        base = urlsplit(base_url)
        path = base.path if base.path.lower().endswith((".php", ".m3u", ".m3u8")) else base.path.rstrip("/") + "/"
        clean_base = urlunsplit((base.scheme or "https", base.netloc, path, "", ""))
        result = urljoin(clean_base, value)
        parts = urlsplit(result)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            return ""
        _ = parts.port  # Reject malformed ports before queuing a request.
        return urlunsplit((parts.scheme, parts.netloc,
                           quote(parts.path, safe="/%:@!$&'()*+,;=-._~"),
                           quote(parts.query, safe="=&;%:@!$'()*+,/?-._~"), ""))
    except ValueError:
        return ""


def attrs(line: str) -> dict[str, str]:
    return {m[0].lower(): m[2] for m in re.findall(r'([\w-]+)\s*=\s*(["\'])(.*?)\2', line)}


def parse_m3u(text: str, base_url: str = "") -> tuple[list[Channel], str]:
    defaults: dict[str, str] = {}
    current: dict[str, str] | None = None
    name = ""
    channels: list[Channel] = []
    used: set[str] = set()
    for line in text.lstrip("\ufeff").splitlines():
        line = line.strip()
        if line.startswith("#EXTM3U"):
            defaults = attrs(line)
        elif line.startswith("#EXTINF:"):
            # Commas inside a quoted attribute are not the title separator.
            split = re.split(r',(?=(?:[^"\']|"[^"]*"|\'[^\']*\')*$)', line, maxsplit=1)
            current = defaults | attrs(split[0])
            name = split[1].strip() if len(split) > 1 else current.get("tvg-name", "Channel")
        elif line and not line.startswith("#") and current is not None:
            url = urljoin(base_url, line)
            if urlsplit(url).scheme not in {"http", "https"}:
                current = None
                continue
            key = hashlib.sha256(url.encode()).hexdigest()[:24]
            if key in used:
                current = None
                continue
            used.add(key)
            mode = current.get("catchup", current.get("catchup-type", "")).lower().strip()
            mode = {"fs": "flussonic", "flussonic-hls": "flussonic", "timeshift": "shift"}.get(mode, mode)
            days_text = current.get("catchup-days", current.get("timeshift", ""))
            try:
                days = max(0, int(days_text)) if days_text else None
            except ValueError:
                days = None
            template = current.get("catchup-source", "")
            if template and mode != "append":
                template = urljoin(base_url, template)
            channels.append(Channel(key, name or "Channel", url, current.get("tvg-id", ""),
                                    current.get("group-title", "") or "Ungrouped", mode, days, template,
                                    logo_url=image_url(current.get("tvg-logo", ""), base_url)))
            current = None
    epg = defaults.get("x-tvg-url", defaults.get("url-tvg", ""))
    # Multiple-guide headers conventionally separate addresses with commas.
    return channels, urljoin(base_url, epg.split(",")[0]) if epg else ""


def replayable(channel: Channel, programme: Programme, now: datetime, fallback: int = 3) -> bool:
    return (channel.catchup and programme.start <= now and programme.end > programme.start
            and programme.start >= now - timedelta(days=channel.archive_days(fallback)))


def provider_zone(name: str):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def catchup_seek_step(channel: Channel) -> int:
    """Return the archive request granularity in seconds, or zero for native seeking."""
    if channel.demo:
        return 0
    if channel.mode in {"xtream", "xc"}:
        return 60
    if channel.mode == "flussonic" or any(token in channel.template for token in ("{utc}", "{start}", "{offset}")):
        return 1
    return 0


def catchup_url(channel: Channel, programme: Programme, source: Source, now: datetime, *, start: datetime | None = None) -> str:
    if not replayable(channel, programme, now, source.default_days):
        raise ValueError("This programme is outside the channel's available catch-up window.")
    if channel.demo:
        return channel.url
    end = min(programme.end, now)
    if start is None:
        start = programme.start
    elif not programme.start <= start < end:
        raise ValueError("Choose a time inside the available programme.")
    duration = max(1, math.ceil((end - start).total_seconds()))
    if channel.mode in {"xtream", "xc"}:
        server, username, password, stream_id = source.address.rstrip("/"), source.username, source.password, channel.stream_id
        if channel.mode == "xc":
            parts = urlsplit(channel.url)
            path = parts.path.strip("/").split("/")
            if len(path) < 3:
                raise ValueError("The channel URL does not contain Xtream catch-up details.")
            username, password, stream_id = path[-3], path[-2], path[-1].split(".")[0]
            prefix = path[:-4] if len(path) >= 4 and path[-4] == "live" else path[:-3]
            server = urlunsplit((parts.scheme, parts.netloc, "/" + "/".join(prefix), "", "")).rstrip("/")
        else:
            username, password = quote(username, safe=""), quote(password, safe="")
        stamp = start.astimezone(provider_zone(source.timezone)).strftime("%Y-%m-%d:%H-%M")
        parts = urlsplit(server)
        path = parts.path.rstrip("/") + f"/timeshift/{username}/{password}/{max(1, math.ceil(duration / 60))}/{stamp}/{stream_id}.ts"
        result = urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))
    elif channel.mode == "flussonic":
        parts = urlsplit(channel.url)
        if parts.path.endswith("/index.m3u8"):
            path = parts.path[:-len("index.m3u8")] + f"index-{int(start.timestamp())}-{duration}.m3u8"
        elif parts.path.endswith("/mpegts"):
            path = parts.path[:-len("mpegts")] + f"timeshift_abs-{int(start.timestamp())}.ts"
        else:
            raise ValueError("Flussonic catch-up needs an index.m3u8 or mpegts channel URL.")
        result = urlunsplit(parts._replace(path=path))
    else:
        values = {"utc": int(start.timestamp()), "utcend": int(end.timestamp()),
                  "start": int(start.timestamp()), "end": int(end.timestamp()),
                  "lutc": int(now.timestamp()), "duration": duration,
                  "offset": max(0, int((now - start).total_seconds()))}
        template = channel.template
        for key, value in values.items():
            template = template.replace("{" + key + "}", str(value))
        if re.search(r"\{[^}]+\}", template):
            raise ValueError("This provider uses a catch-up template that is not supported yet.")
        result = channel.url + template if channel.mode == "append" else template
    return http_url(result)
