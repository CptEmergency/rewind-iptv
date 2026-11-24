"""Xtream on-demand catalogs and playback URLs, independent of the UI."""

from dataclasses import dataclass, replace
import re
from urllib.parse import quote, urlsplit

from .core import Source, image_url
from .provider import ProviderError, api, endpoint_url, integer, list_items


@dataclass(frozen=True)
class Title:
    key: str
    name: str
    kind: str
    category: str = "Ungrouped"
    year: str = ""
    plot: str = ""
    url: str = ""
    needs_info: bool = False
    image_url: str = ""


@dataclass(frozen=True)
class Episode:
    key: str
    name: str
    season: int
    number: int
    url: str
    plot: str = ""


def text(value):
    return str(value) if value is not None else ""


def media_url(source, route, identifier, extension="mp4", direct=""):
    if urlsplit(text(direct)).scheme in {"http", "https"}:
        return text(direct)
    if not str(identifier).isdigit():
        raise ProviderError("The provider returned an invalid video identifier.")
    extension = text(extension).lstrip(".")
    if not re.fullmatch(r"[A-Za-z0-9]{1,8}", extension):
        extension = "mp4"
    path = f"{route}/{quote(source.username, safe='')}/{quote(source.password, safe='')}/{identifier}.{extension}"
    return endpoint_url(source, path, {})


def load_catalog(source: Source, kind: str) -> list[Title]:
    if source.kind != "xtream" or kind not in {"movies", "series"}:
        raise ProviderError("Connect an Xtream Codes account to browse Movies and Series.")
    category_action = "get_vod_categories" if kind == "movies" else "get_series_categories"
    try:
        categories = {text(item.get("category_id")): text(item.get("category_name"))
                      for item in list_items(api(source, category_action)) if isinstance(item, dict)}
    except ProviderError:
        categories = {}
    payload = list_items(api(source, "get_vod_streams" if kind == "movies" else "get_series"))
    result = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        key = text(item.get("stream_id" if kind == "movies" else "series_id"))
        if not key.isdigit():
            continue
        extension = item.get("container_extension")
        year = text(item.get("year") or item.get("releaseDate") or item.get("release_date"))[:4]
        result.append(Title(key, text(item.get("name")) or "Untitled", kind,
                            categories.get(text(item.get("category_id")), "Ungrouped") or "Ungrouped",
                            year, text(item.get("plot")),
                            media_url(source, "movie", key, extension or "mp4", item.get("direct_source")) if kind == "movies" else "",
                            kind == "movies" and not extension and not item.get("direct_source"),
                            image_url([item.get("stream_icon"), item.get("cover"), item.get("cover_big"), item.get("movie_image")], source.address)))
    return result


def resolve_movie(source: Source, title: Title) -> Title:
    if not title.needs_info:
        return title
    payload = api(source, "get_vod_info", vod_id=title.key)
    data = (payload.get("movie_data") or {}) if isinstance(payload, dict) else {}
    info = (payload.get("info") or {}) if isinstance(payload, dict) else {}
    if not isinstance(data, dict) or not isinstance(info, dict):
        raise ProviderError("The provider returned unsupported movie details.")
    return replace(title, url=media_url(source, "movie", title.key, data.get("container_extension") or "mp4", data.get("direct_source")),
                   plot=text(info.get("plot")) or title.plot, needs_info=False,
                   image_url=image_url(info.get("movie_image") or info.get("cover_big"), source.address) or title.image_url)


def load_episodes(source: Source, title: Title) -> list[Episode]:
    payload = api(source, "get_series_info", series_id=title.key)
    if not isinstance(payload, dict):
        raise ProviderError("The provider did not return series episodes.")
    raw = payload.get("episodes") or {}
    groups = raw.items() if isinstance(raw, dict) else [("1", raw)]
    result = []
    for season_key, entries in groups:
        season_match = re.search(r"\d+", text(season_key))
        default_season = int(season_match[0]) if season_match else 1
        try:
            entries = list_items(entries)
        except ProviderError:
            continue
        for index, item in enumerate(entries):
            if not isinstance(item, dict) or not text(item.get("id")).isdigit():
                continue
            info = item.get("info") if isinstance(item.get("info"), dict) else {}
            result.append(Episode(text(item["id"]), text(item.get("title")) or f"Episode {index + 1}",
                                  integer(item.get("season"), default_season),
                                  integer(item.get("episode_num"), index + 1),
                                  media_url(source, "series", item["id"], item.get("container_extension") or "mp4", item.get("direct_source")),
                                  text(info.get("plot"))))
    return sorted(result, key=lambda item: (item.season, item.number, item.key))


def demo_catalog(channels, kind):
    from pathlib import Path
    url = channels[0].url if channels else ""
    cover = (Path(__file__).resolve().parents[1] / "assets" / ("demo-movie.svg" if kind == "movies" else "demo-series.svg")).as_uri()
    names = ["Coastal Light", "A Day in the City"] if kind == "movies" else ["Wild Horizons", "The Long View"]
    return [Title(str(index), name, kind, "Demo library", "2026",
                  "Sample library item playing the local demo test video.", url if kind == "movies" else "", image_url=cover)
            for index, name in enumerate(names, 1)]


def demo_episodes(channels):
    return [Episode(f"{season}-{number}", f"Episode {number}", season, number, channels[0].url,
                    "Sample episode playing the local demo test video.")
            for season in (1, 2) for number in (1, 2)]
