"""Provider requests are made on a worker thread, never on the UI thread."""

from __future__ import annotations

import base64
import gzip
import io
import json
import socket
import ssl
import tempfile
import threading
from collections import OrderedDict
from contextlib import nullcontext
from datetime import datetime
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

from .core import UTC, Channel, Programme, Source, http_url, image_url, parse_m3u
from .guide import GuideStore, read_xmltv


# Matches Lume's lumeCatalogUserAgent in Services/Network/APIClient.swift.
# Qt Multimedia manages the headers for actual video playback separately.
PROVIDER_HEADERS = {"User-Agent": "VLC/3.0.20 LibVLC/3.0.20", "Accept": "*/*"}


class ProviderSession:
    """Keep provider cookies in memory and serialize catalog/guide requests."""
    def __init__(self):
        self.lock = threading.RLock()
        self.cookies = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.cookies))

    def open(self, request, timeout=30):
        return self.opener.open(request, timeout=timeout)


_sessions = OrderedDict()
_sessions_lock = threading.Lock()


def session_for(source: Source, reset=False) -> ProviderSession:
    with _sessions_lock:
        key = source.key
        if reset or key not in _sessions:
            _sessions[key] = ProviderSession()
        _sessions.move_to_end(key)
        session = _sessions[key]
        while len(_sessions) > 8:
            _sessions.popitem(last=False)
        return session


class ProviderError(ValueError):
    """A credential-free explanation suitable for showing to the user."""


def network_error(error: Exception) -> ProviderError:
    if isinstance(error, HTTPError):
        if error.code in {401, 403}:
            return ProviderError(f"The provider refused the connection (HTTP {error.code}). Check your account details and whether this address is allowed by your provider.")
        if error.code == 404:
            return ProviderError("The provider address was not found (HTTP 404). Check the complete playlist link or the Xtream server address and port.")
        if error.code == 429:
            return ProviderError("The provider is limiting requests (HTTP 429). Wait a little before connecting again.")
        if error.code == 512:
            return ProviderError("The server returned HTTP 512, a provider-specific error with no standard meaning. If the same link works in VLC, the server may require an additional request setting Rewind does not yet send.")
        return ProviderError(f"The provider returned HTTP {error.code}. Try again later or check the address with your provider.")
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, ssl.SSLCertVerificationError):
        return ProviderError("The provider's HTTPS certificate could not be verified. Check your computer's date and the address supplied by your provider.")
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return ProviderError("The provider did not respond within 30 seconds. Check the server address, port and internet connection, then try again.")
    if isinstance(reason, socket.gaierror):
        return ProviderError("The provider's server name could not be found. Check the address and internet connection.")
    return ProviderError("Could not connect to the provider. Check the server address, port and internet connection.")


def request(url: str, limit: int = 32 * 1024 * 1024, session: ProviderSession | None = None) -> bytes:
    req = Request(http_url(url), headers=PROVIDER_HEADERS)
    try:
        with session.lock if session else nullcontext():
            with (session.open(req, timeout=30) if session else urlopen(req, timeout=30)) as response:
                data = response.read(limit + 1)
    except (HTTPError, URLError, TimeoutError, ConnectionError, OSError) as error:
        raise network_error(error) from None
    if len(data) > limit:
        raise ProviderError(f"The provider response exceeds the {limit // (1024 * 1024)} MB download limit.")
    if data.startswith(b"\x1f\x8b"):
        # Some providers gzip playlists even without content negotiation.
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as compressed:
                data = compressed.read(limit + 1)
        except (OSError, EOFError):
            raise ProviderError("The provider returned an incomplete compressed playlist. Try connecting again.") from None
        if len(data) > limit:
            raise ProviderError(f"The unpacked provider response exceeds the {limit // (1024 * 1024)} MB limit.")
    return data


def normalise_xtream_address(address: str) -> str:
    parts = urlsplit(http_url(address))
    path = parts.path.rstrip("/")
    if path.rsplit("/", 1)[-1].lower() in {"get.php", "player_api.php", "xmltv.php"}:
        path = path.rsplit("/", 1)[0]
    # Preserve provider-specific parameters, as Lume's URLComponents builder
    # does, while replacing any pasted credentials with the account fields.
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
             if key.lower() not in {"username", "password", "action", "type", "output"}]
    return urlunsplit((parts.scheme, parts.netloc, path, urlencode(query, quote_via=quote), ""))


def endpoint_url(source: Source, endpoint: str, params) -> str:
    parts = urlsplit(source.address)
    query = parse_qsl(parts.query, keep_blank_values=True) + list(params.items())
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/") + "/" + endpoint,
                       urlencode(query, quote_via=quote), ""))


def api_url(source: Source, action: str = "", **extra) -> str:
    params = {"username": source.username, "password": source.password} | extra
    if action:
        params["action"] = action
    return endpoint_url(source, "player_api.php", params)


def api(source: Source, action: str = "", **extra):
    stage = {"": "Account login", "get_live_categories": "Channel categories",
             "get_live_streams": "Live channel list", "get_simple_data_table": "Channel history",
             "get_vod_categories": "Movie categories", "get_vod_streams": "Movie library",
             "get_vod_info": "Movie details", "get_series_categories": "Series categories",
             "get_series": "Series library", "get_series_info": "Series episodes"}.get(action, "Provider request")
    try:
        limit = 128 * 1024 * 1024 if action in {"get_vod_streams", "get_series"} else 32 * 1024 * 1024
        return json.loads(request(api_url(source, action, **extra), limit=limit, session=session_for(source)))
    except ProviderError as error:
        raise ProviderError(f"{stage}: {error}") from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ProviderError("This address did not return an Xtream API response. Check the Xtream server address, or use the M3U playlist tab for a playlist link.") from None


def integer(value, fallback=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def list_items(payload):
    # Xtream panels may encode a list as an object keyed by stream/category id.
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and all(isinstance(value, dict) for value in payload.values()):
        return list(payload.values())
    raise ProviderError("The provider did not return a supported channel list.")


def load_channels(source: Source) -> tuple[list[Channel], Source]:
    http_url(source.address)
    if source.kind == "m3u":
        text = request(source.address, limit=128 * 1024 * 1024, session=session_for(source, reset=True)).decode("utf-8-sig", errors="replace")
        if "#EXTINF:" not in text:
            if text.lstrip().startswith(("{", "[")):
                raise ProviderError("This link returned an API response rather than an M3U playlist. Try the Xtream Codes tab with the server, username and password.")
            raise ProviderError("The address did not return an M3U channel list. Paste the complete direct playlist download link, rather than a website or account page.")
        channels, epg = parse_m3u(text, source.address)
        if not source.epg:
            source.epg = epg
    else:
        # Lume trims usernames when saving a playlist. Apply the same rule to
        # pasted input and to restored settings, before building any requests.
        # Passwords remain byte-for-byte as entered.
        source.username = source.username.strip()
        if not source.username or not source.password:
            raise ProviderError("Enter your provider username and password. The username cannot contain only whitespace.")
        source.address = normalise_xtream_address(source.address)
        session_for(source, reset=True)
        info = api(source)
        user = info.get("user_info", {}) if isinstance(info, dict) else {}
        if user.get("auth") not in (1, "1", True):
            raise ProviderError("The provider did not accept these account details. Check the username, password and account status.")
        source.timezone = info.get("server_info", {}).get("timezone") or source.timezone
        maximum = integer(user.get("max_connections"))
        source.max_connections = maximum if maximum > 0 else None
        try:
            categories = {str(item["category_id"]): item["category_name"] for item in list_items(api(source, "get_live_categories"))}
        except Exception:
            categories = {}
        streams = list_items(api(source, "get_live_streams"))
        channels = []
        for item in streams:
            sid = str(item.get("stream_id", ""))
            if not sid.isdigit():
                continue
            parts = urlsplit(source.address)
            stream_base = urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))
            url = (f"{stream_base}/live/{quote(source.username, safe='')}/"
                   f"{quote(source.password, safe='')}/{sid}.ts")
            if parts.query:
                url += "?" + parts.query
            days = integer(item.get("tv_archive_duration")) or None
            channels.append(Channel(sid, item.get("name", "Channel"), url, str(item.get("epg_channel_id") or f"xtream-{sid}"),
                                    categories.get(str(item.get("category_id")), "Ungrouped"),
                                    "xtream" if integer(item.get("tv_archive")) > 0 else "", days,
                                    stream_id=sid, logo_url=image_url(item.get("stream_icon"), source.address)))
        if not source.epg:
            source.epg = endpoint_url(source, "xmltv.php", {"username": source.username, "password": source.password})
    if not channels:
        raise ProviderError("No HTTP video channels were found in this source.")
    return channels, source


def refresh_guide(source: Source, channels: list[Channel], store: GuideStore) -> int:
    if not source.epg:
        return 0
    known = {channel.epg_id for channel in channels if channel.epg_id}
    req = Request(http_url(source.epg), headers=PROVIDER_HEADERS)
    with tempfile.TemporaryDirectory(prefix="rewind-guide-") as directory:
        path = Path(directory) / "guide.xml"
        session = session_for(source)
        with session.lock:
            try:
                with session.open(req, timeout=30) as response, path.open("wb") as output:
                    total = 0
                    while chunk := response.read(1024 * 1024):
                        total += len(chunk)
                        if total > 256 * 1024 * 1024:
                            raise ValueError("The programme guide is larger than 256 MB.")
                        output.write(chunk)
            except (HTTPError, URLError, TimeoutError, ConnectionError, OSError) as error:
                raise network_error(error) from None
        return store.merge(source.key, read_xmltv(path, known))


def archive_guide(source: Source, channel: Channel, store: GuideStore) -> int:
    """Ask Xtream for its channel-specific schedule as well as XMLTV history."""
    if source.kind != "xtream" or not channel.epg_id:
        return 0
    payload = api(source, "get_simple_data_table", stream_id=channel.stream_id)
    programmes = []
    for item in payload.get("epg_listings", []):
        try:
            start = datetime.fromtimestamp(int(item["start_timestamp"]), UTC)
            end = datetime.fromtimestamp(int(item.get("stop_timestamp", item.get("end_timestamp"))), UTC)
            def decoded(value):
                try:
                    return base64.b64decode(value, validate=True).decode("utf-8")
                except (ValueError, UnicodeDecodeError):
                    return value
            if end > start:
                programmes.append(Programme(channel.epg_id, decoded(item.get("title", "Programme")), start, end,
                                            decoded(item.get("description", ""))))
        except (ValueError, TypeError, KeyError):
            continue
    # This endpoint covers just one channel, so it must not withdraw the other
    # channels' future schedules. Insert/update without snapshot pruning.
    if programmes:
        with store.connect() as db:
            db.executemany("INSERT INTO programmes VALUES(?,?,?,?,?,?) ON CONFLICT(source,channel,start) "
                           "DO UPDATE SET title=excluded.title,end=excluded.end,description=excluded.description",
                           [(source.key, p.channel, p.title, int(p.start.timestamp()), int(p.end.timestamp()), p.description)
                            for p in programmes])
    return len(programmes)
