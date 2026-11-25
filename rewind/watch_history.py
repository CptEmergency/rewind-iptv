"""Local watch history and resume positions, scoped to the connected source."""

from contextlib import closing
from dataclasses import dataclass
import sqlite3
import time


@dataclass(frozen=True)
class WatchItem:
    title_id: str
    title: str
    episode_id: str = ""
    episode: str = ""
    season: int = 0
    number: int = 0

    @classmethod
    def from_title(cls, title, episode=None):
        if episode is None:
            return cls(title.key, title.name)
        return cls(title.key, title.name, episode.key, episode.name, episode.season, episode.number)

    @property
    def label(self):
        if self.episode_id:
            return f"{self.title} · S{self.season:02d} E{self.number:02d} · {self.episode}"
        return self.title


@dataclass(frozen=True)
class WatchEntry:
    item: WatchItem
    position_ms: int
    duration_ms: int
    completed: bool
    watched_at: int

    @property
    def resume_ms(self):
        return 0 if self.completed else self.position_ms


@dataclass
class PlaybackSession:
    source_key: str
    item: WatchItem
    resume_ms: int
    position_ms: int = 0
    duration_ms: int = 0
    completed: bool = False
    dirty: bool = False
    saved_at: float = 0


def format_position(milliseconds):
    minutes, seconds = divmod(milliseconds // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


class WatchHistory:
    COLUMNS = "title_id, title, episode_id, episode, season, number, position_ms, duration_ms, completed, watched_at"

    def __init__(self, path):
        self.path = path

    def record(self, session):
        item = session.item
        with closing(sqlite3.connect(self.path, timeout=0.2)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS history (
                source TEXT, title_id TEXT, title TEXT, episode_id TEXT, episode TEXT,
                season INTEGER, number INTEGER, position_ms INTEGER, duration_ms INTEGER,
                completed INTEGER, watched_at INTEGER,
                PRIMARY KEY(source, title_id, episode_id))""")
            db.execute("""INSERT INTO history VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source, title_id, episode_id) DO UPDATE SET
                title=excluded.title, episode=excluded.episode, season=excluded.season, number=excluded.number,
                position_ms=excluded.position_ms, duration_ms=excluded.duration_ms,
                completed=excluded.completed, watched_at=excluded.watched_at""",
                (session.source_key, item.title_id, item.title, item.episode_id, item.episode, item.season,
                 item.number, session.position_ms, session.duration_ms, session.completed, time.time_ns()))

    def read(self, where, args):
        if not self.path.is_file():
            return []
        with closing(sqlite3.connect(self.path, timeout=0.2)) as db:
            rows = db.execute(f"SELECT {self.COLUMNS} FROM history {where}", args).fetchall()
        return [WatchEntry(WatchItem(*row[:6]), row[6], row[7], bool(row[8]), row[9]) for row in rows]

    def recent(self, source_key):
        return self.read("WHERE source=? ORDER BY watched_at DESC", (source_key,))

    def find(self, source_key, item):
        rows = self.read("WHERE source=? AND title_id=? AND episode_id=?", (source_key, item.title_id, item.episode_id))
        return rows[0] if rows else None
