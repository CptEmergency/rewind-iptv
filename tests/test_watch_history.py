from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rewind.watch_history import PlaybackSession, WatchHistory, WatchItem


class WatchHistoryTests(unittest.TestCase):
    def test_progress_is_separate_by_account_title_and_episode(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite3"
            store = WatchHistory(path)
            movie = WatchItem("10", "A film")
            pilot = WatchItem("10", "A series", "100", "Pilot", 1, 1)
            finale = WatchItem("10", "A series", "105", "Finale", 1, 6)
            self.assertEqual(store.recent("account-a"), [])
            store.record(PlaybackSession("account-a", movie, 0, position_ms=14000, duration_ms=120000))
            store.record(PlaybackSession("account-a", pilot, 0, position_ms=62000, duration_ms=62000, completed=True))
            store.record(PlaybackSession("account-a", finale, 0, position_ms=35000, duration_ms=60000))
            store.record(PlaybackSession("account-b", movie, 0, position_ms=500, duration_ms=120000))
            store.record(PlaybackSession("account-a", movie, 0, position_ms=25000, duration_ms=120000))

            reopened = WatchHistory(path)
            self.assertEqual([entry.item for entry in reopened.recent("account-a")], [movie, finale, pilot])
            self.assertEqual(reopened.find("account-a", movie).resume_ms, 25000)
            self.assertEqual(reopened.find("account-b", movie).resume_ms, 500)
            self.assertTrue(reopened.find("account-a", pilot).completed)
            self.assertEqual(reopened.find("account-a", pilot).resume_ms, 0)
            self.assertEqual(reopened.find("account-a", finale).resume_ms, 35000)
            self.assertIsNone(reopened.find("account-b", pilot))
