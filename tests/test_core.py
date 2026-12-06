import gzip
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path

from rewind.core import UTC, Channel, Programme, Source, catchup_seek_step, catchup_url, parse_m3u, replayable
from rewind.guide import GuideStore, read_xmltv, xmltv_date


class CatchupTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 22, 12, tzinfo=UTC)
        self.source = Source("xtream", "https://example.com", "user", "pass")
        self.channel = Channel("1", "News", "https://example.com/live/user/pass/1.ts", "news", mode="xtream", days=3, stream_id="1")

    def programme(self, hours):
        start = self.now - timedelta(hours=hours)
        return Programme("news", "News", start, start + timedelta(hours=1))

    def test_three_day_boundary_and_expiry(self):
        self.assertTrue(replayable(self.channel, self.programme(72), self.now))
        self.assertFalse(replayable(self.channel, self.programme(72.001), self.now))
        self.assertIn("/timeshift/user/pass/60/2026-11-19:12-00/1.ts", catchup_url(self.channel, self.programme(72), self.source, self.now))

    def test_explicit_one_day_provider_is_respected(self):
        self.channel.days = 1
        self.assertFalse(replayable(self.channel, self.programme(48), self.now))
        with self.assertRaises(ValueError):
            catchup_url(self.channel, self.programme(48), self.source, self.now)

    def test_unknown_depth_offers_three_days(self):
        self.channel.days = None
        self.assertTrue(replayable(self.channel, self.programme(72), self.now))
        self.assertFalse(replayable(self.channel, self.programme(73), self.now))

    def test_future_and_non_archive_are_rejected(self):
        self.assertFalse(replayable(self.channel, self.programme(-1), self.now))
        self.channel.mode = ""
        self.assertFalse(replayable(self.channel, self.programme(1), self.now))

    def test_timezone_and_credentials(self):
        self.source.timezone = "America/New_York"
        self.source.username = "user/name"
        self.source.password = "p a#ss"
        url = catchup_url(self.channel, self.programme(72), self.source, self.now)
        self.assertIn("/user%2Fname/p%20a%23ss/60/2026-11-19:07-00/", url)

    def test_shifted_xtream_request_keeps_the_programme_end(self):
        self.source.timezone = "America/New_York"
        programme = self.programme(48)
        start = programme.start + timedelta(minutes=23)
        self.assertIn("/timeshift/user/pass/37/2026-11-20:07-23/1.ts",
                      catchup_url(self.channel, programme, self.source, self.now, start=start))
        self.assertEqual(catchup_seek_step(self.channel), 60)
        for outside in (programme.start - timedelta(seconds=1), programme.end):
            with self.assertRaises(ValueError):
                catchup_url(self.channel, programme, self.source, self.now, start=outside)

    def test_shifted_m3u_request_uses_seconds_and_original_end(self):
        programme = self.programme(48)
        start = programme.start + timedelta(seconds=75)
        self.channel.mode = "append"
        self.channel.template = "?utc={utc}&duration={duration}&utcend={utcend}"
        self.assertEqual(catchup_seek_step(self.channel), 1)
        self.assertTrue(catchup_url(self.channel, programme, self.source, self.now, start=start).endswith(
            f"?utc={int(start.timestamp())}&duration=3525&utcend={int(programme.end.timestamp())}"))
        self.channel.template = "?archive=recording"
        self.assertEqual(catchup_seek_step(self.channel), 0)

    def test_in_progress_request_is_clamped_to_now(self):
        url = catchup_url(self.channel, self.programme(.25), self.source, self.now)
        self.assertIn("/15/", url)

    def test_flussonic_query_is_preserved(self):
        self.channel.mode = "flussonic"
        self.channel.url = "https://example.com/news/index.m3u8?token=demo"
        url = catchup_url(self.channel, self.programme(48), self.source, self.now)
        self.assertIn(f"index-{int(self.programme(48).start.timestamp())}-3600.m3u8?token=demo", url)

    def test_append_template(self):
        self.channel.mode = "append"
        self.channel.template = "?utc={utc}&duration={duration}&utcend={utcend}"
        url = catchup_url(self.channel, self.programme(48), self.source, self.now)
        self.assertIn(f"?utc={int(self.programme(48).start.timestamp())}&duration=3600", url)
        self.channel.template = "?unsupported={magic}"
        with self.assertRaises(ValueError):
            catchup_url(self.channel, self.programme(48), self.source, self.now)

    def test_m3u_xc_uses_its_own_credentials(self):
        self.channel.mode = "xc"
        self.channel.url = "https://panel.example/prefix/live/a/b/99.m3u8"
        url = catchup_url(self.channel, self.programme(48), Source(kind="m3u"), self.now)
        self.assertTrue(url.startswith("https://panel.example/prefix/timeshift/a/b/60/"))
        self.assertTrue(url.endswith("/99.ts"))


class PlaylistTests(unittest.TestCase):
    def test_header_defaults_and_channel_override(self):
        text = '''#EXTM3U x-tvg-url="guide.xml.gz" catchup="append" catchup-days="3" catchup-source="?utc={utc}"
#EXTINF:-1 tvg-id="news" group-title="News, World",News, International
live/news.m3u8
#EXTINF:-1 tvg-id="live" catchup="none",Live Only
live/only.ts
'''
        channels, guide = parse_m3u(text, "https://example.com/tv/playlist.m3u")
        self.assertEqual(guide, "https://example.com/tv/guide.xml.gz")
        self.assertEqual(channels[0].name, "News, International")
        self.assertEqual(channels[0].group, "News, World")
        self.assertEqual(channels[0].url, "https://example.com/tv/live/news.m3u8")
        self.assertTrue(channels[0].catchup)
        self.assertFalse(channels[1].catchup)

    def test_alias_unknown_depth_and_bom(self):
        channels, _ = parse_m3u('\ufeff#EXTM3U\n#EXTINF:-1 catchup="fs",Nature\nhttps://example.com/index.m3u8')
        self.assertEqual(channels[0].mode, "flussonic")
        self.assertIsNone(channels[0].days)

    def test_unbuildable_and_explicitly_disabled_channels(self):
        channels, _ = parse_m3u('''#EXTM3U
#EXTINF:-1 catchup="default",Missing template
https://example.com/1
#EXTINF:-1 catchup="fs" catchup-days="0",Disabled
https://example.com/2
#EXTINF:-1,Unsafe local file
file:///etc/passwd
''')
        self.assertEqual(len(channels), 2)
        self.assertFalse(any(c.catchup for c in channels))


class GuideTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        self.store = GuideStore(self.path / "guide.sqlite3")
        self.now = datetime(2026, 11, 22, 12, tzinfo=UTC)

    def show(self, hours, title="Programme", channel="news"):
        start = self.now + timedelta(hours=hours)
        return Programme(channel, title, start, start + timedelta(hours=1))

    def all(self, source="one", channel="news"):
        return self.store.window(source, channel, self.now - timedelta(days=20), self.now + timedelta(days=2))

    def test_refresh_keeps_past_three_days_and_removes_withdrawn_future(self):
        self.store.merge("one", [self.show(-72), self.show(-48), self.show(1, "Withdrawn")], self.now)
        self.store.merge("one", [self.show(2, "New schedule")], self.now)
        self.assertEqual([p.title for p in self.all()], ["Programme", "Programme", "New schedule"])

    def test_expiry_source_isolation_and_upsert(self):
        self.store.merge("one", [self.show(-15 * 24), self.show(-72, "Old title")], self.now)
        self.store.merge("two", [self.show(-72, "Other provider")], self.now)
        self.store.merge("one", [self.show(-72, "Corrected title")], self.now)
        self.assertEqual([p.title for p in self.all()], ["Corrected title"])
        self.assertEqual([p.title for p in self.all("two")], ["Other provider"])

    def test_empty_and_broken_import_preserve_existing_guide(self):
        self.store.merge("one", [self.show(-48), self.show(1)], self.now)
        self.store.merge("one", [], self.now)
        self.assertEqual(len(self.all()), 2)
        def broken():
            yield self.show(-48, "Must roll back")
            raise ET.ParseError("Truncated XML")
        with self.assertRaises(ET.ParseError):
            self.store.merge("one", broken(), self.now)
        self.assertEqual(self.all()[0].title, "Programme")

    def test_gzipped_xmltv_and_offset(self):
        path = self.path / "guide.xml.gz"
        xml = '''<tv><channel id="news"><display-name>News</display-name></channel>
<programme channel="news" start="20261119130000 +0100" stop="20261119140000 +0100"><title>Three days ago</title><desc>Archive test</desc></programme>
<programme channel="unknown" start="20261119130000 +0100" stop="20261119140000 +0100"><title>Ignored</title></programme></tv>'''
        path.write_bytes(gzip.compress(xml.encode()))
        count = self.store.merge("one", read_xmltv(path, {"news"}), self.now)
        self.assertEqual(count, 1)
        self.assertEqual(self.all()[0].start, self.now - timedelta(days=3))
        self.assertEqual(self.all()[0].description, "Archive test")

    def test_xmltv_without_timezone_defaults_to_utc(self):
        self.assertEqual(xmltv_date("20261122120000"), self.now)


if __name__ == "__main__":
    unittest.main()
