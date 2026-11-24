"""SQLite guide history and streaming XMLTV ingestion."""

from __future__ import annotations

import gzip
import sqlite3
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path

from .core import UTC, Programme


def xmltv_date(raw: str) -> datetime:
    raw = raw.strip()
    stamp, _, offset = raw.partition(" ")
    stamp = stamp.ljust(14, "0")
    return datetime.strptime(stamp + " " + (offset.strip() or "+0000"), "%Y%m%d%H%M%S %z").astimezone(UTC)


def read_xmltv(path: Path, known_channels: set[str]):
    with path.open("rb") as probe:
        compressed = probe.read(2) == b"\x1f\x8b"
    opener = gzip.open if compressed else open
    with opener(path, "rb") as stream:
        context = ET.iterparse(stream, events=("start", "end"))
        _, root = next(context)
        for event, element in context:
            if event != "end":
                continue
            if element.tag == "channel":
                root.clear()
            if element.tag != "programme":
                continue
            channel = element.get("channel", "")
            if channel in known_channels:
                try:
                    start = xmltv_date(element.get("start", ""))
                    end = xmltv_date(element.get("stop", ""))
                    title = element.findtext("title", "").strip()
                    if title and end > start:
                        yield Programme(channel, title, start, end, element.findtext("desc", ""))
                except ValueError:
                    pass
            element.clear()
            root.clear()


class GuideStore:
    def __init__(self, path: Path):
        self.path = path
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS programmes (
                source TEXT, channel TEXT, title TEXT, start INTEGER, end INTEGER, description TEXT,
                PRIMARY KEY(source, channel, start))""")
            db.execute("CREATE INDEX IF NOT EXISTS guide_window ON programmes(source, channel, start, end)")

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def merge(self, source: str, programmes, now: datetime | None = None) -> int:
        """A failed parse rolls back. Past listings survive a rolling guide feed."""
        now = now or datetime.now(UTC)
        count = 0
        with self.connect() as db:
            db.execute("CREATE TEMP TABLE seen(channel TEXT, start INTEGER, PRIMARY KEY(channel, start))")
            for programme in programmes:
                values = (source, programme.channel, programme.title, int(programme.start.timestamp()),
                          int(programme.end.timestamp()), programme.description)
                db.execute("INSERT INTO programmes VALUES(?,?,?,?,?,?) ON CONFLICT(source,channel,start) "
                           "DO UPDATE SET title=excluded.title,end=excluded.end,description=excluded.description", values)
                db.execute("INSERT OR IGNORE INTO seen VALUES(?,?)", (programme.channel, int(programme.start.timestamp())))
                count += 1
            if count:
                # An empty feed cannot erase the guide. Remove withdrawn future
                # slots only after a non-empty successful import, for this source.
                db.execute("DELETE FROM programmes WHERE source=? AND end>? AND NOT EXISTS "
                           "(SELECT 1 FROM seen WHERE seen.channel=programmes.channel AND seen.start=programmes.start)",
                           (source, int(now.timestamp())))
            db.execute("DELETE FROM programmes WHERE source=? AND start<?", (source, int((now - timedelta(days=14)).timestamp())))
        return count

    def window(self, source: str, channel: str, start: datetime, end: datetime) -> list[Programme]:
        with self.connect() as db:
            rows = db.execute("SELECT channel,title,start,end,description FROM programmes "
                              "WHERE source=? AND channel=? AND end>? AND start<? ORDER BY start",
                              (source, channel, int(start.timestamp()), int(end.timestamp()))).fetchall()
        return [Programme(row[0], row[1], datetime.fromtimestamp(row[2], UTC),
                          datetime.fromtimestamp(row[3], UTC), row[4]) for row in rows]
