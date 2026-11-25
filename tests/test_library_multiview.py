import gc
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")
os.environ.setdefault("QT_AUDIO_BACKEND", "pulseaudio")
os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")
os.environ.setdefault("XDG_CACHE_HOME", "/tmp/rewind-test-cache")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from rewind.app import MainWindow
from rewind.catalog import Title
from rewind.core import Channel, Source
from rewind.watch_history import WatchItem
from tests.test_gui import FakeProvider


class LibraryAndMultiviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="rewind-library-")
        self.path = Path(self.temporary.name)
        self.window = MainWindow(self.path)
        self.window.show()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.temporary.cleanup()
        gc.collect()

    def wait(self, predicate, seconds=20):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            QTest.qWait(40)
        self.fail("Timed out: " + self.window.status.text() + " / " + self.window.library.message.text())

    def connect_provider(self):
        provider = FakeProvider(self.path)
        self.addCleanup(provider.close)
        self.window.load_source(provider.source)
        self.wait(lambda: self.window.source is not None and not self.window.jobs)
        return provider

    def demo(self):
        self.window.load_demo()
        self.wait(lambda: bool(self.window.channels) and self.window.decoded_frames > 3)

    def test_movie_library_search_and_playback_over_http(self):
        provider = self.connect_provider()
        w = self.window
        w.navigation["movies"].click()
        self.wait(lambda: w.library.title_list.count() == 1 and not w.jobs)
        self.assertEqual(w.library.titles[0].name, "Sample Film")
        self.assertEqual(w.library.titles[0].category, "Cinema")
        w.library.search.setText("no match")
        self.wait(lambda: w.library.title_list.count() == 0)
        w.library.search.setText("sample")
        self.wait(lambda: w.library.title_list.count() == 1)
        poster = w.library.title_list.item(0)
        area = w.library.title_list.visualItemRect(poster)
        QTest.mouseClick(w.library.title_list.viewport(), Qt.MouseButton.LeftButton, pos=area.center())
        self.wait(lambda: "Alex River" in w.library.detail_cast.text())
        self.assertGreaterEqual(w.library.title_list.iconSize().height(), 200)
        self.assertEqual(w.library.views.currentWidget(), w.library.details)
        self.assertTrue(w.player.source().isEmpty())
        self.assertEqual(w.library.detail_plot.text(), "A longer movie synopsis from the provider.")
        self.assertIn("8.4", w.library.detail_rating.text())
        self.assertTrue(w.library.open_button.isVisible())
        w.library.open_button.click()
        self.wait(lambda: w.decoded_frames > 5)
        self.assertEqual(w.player.source().path(), "/movie/demo/secret/201.mp4")
        self.assertEqual(w.playback_type, "movie")
        self.assertTrue(w.seek.isEnabled())
        self.assertTrue(w.guide_panel.isHidden())
        self.assertTrue(w.return_button.isVisible())
        self.assertIn("/movie/demo/secret/201.mp4", provider.paths)
        w.expand_video_button.click()
        self.assertTrue(w.sidebar.isHidden())
        w.expand_video_button.click()
        self.assertTrue(w.sidebar.isVisible())
        self.assertTrue(w.guide_panel.isHidden())
        w.expand_video_button.click()
        w.return_button.click()
        self.assertEqual(w.pages.currentWidget(), w.library)
        self.assertTrue(w.sidebar.isVisible())
        self.assertTrue(w.player.source().isEmpty())
        self.assertEqual(w.library.title_list.count(), 1)

    def test_multiview_tile_fullscreen_keeps_stream_and_audio_and_returns_on_stop(self):
        self.demo()
        w = self.window
        w.switch_section("multiview")
        w.multiview.add_channel(w.channels[0])
        tile = w.multiview.tiles[0]
        self.wait(lambda: tile.frames > 3)
        source = tile.player.source()
        frames = tile.frames
        tile.fullscreen_button.click()
        self.wait(lambda: tile.video.isFullScreen() and tile.frames > frames + 3)
        self.assertFalse(tile.audio.isMuted())
        self.assertEqual(tile.player.source(), source)
        self.assertEqual(sum(item.channel is not None for item in w.multiview.tiles), 1)
        tile.video.exit_button.click()
        self.assertFalse(tile.video.isFullScreen())
        tile.fullscreen_button.click()
        w.switch_section("live")
        self.assertFalse(tile.video.isFullScreen())
        self.assertTrue(tile.player.source().isEmpty())

    def test_series_season_selection_and_episode_playback_over_http(self):
        provider = self.connect_provider()
        w = self.window
        w.navigation["series"].click()
        self.wait(lambda: w.library.title_list.count() == 1 and not w.jobs)
        w.library.select_title(w.library.title_list.item(0))
        self.wait(lambda: w.library.seasons.count() == 2 and not w.jobs)
        self.assertEqual(w.library.seasons.currentData(), 1)
        self.assertEqual(w.library.episode_list.count(), 2)
        self.assertIn("Pilot", w.library.episode_list.item(0).text())
        self.assertEqual(w.library.detail_cast.text(), "Casey Park")
        self.assertIn("7.8", w.library.detail_rating.text())
        w.library.seasons.setCurrentIndex(1)
        self.assertEqual(w.library.episode_list.count(), 1)
        w.library.episode_list.setCurrentRow(0)
        self.assertEqual(w.library.detail_plot.text(), "The series synopsis.")
        title = w.library.selected_title
        episode = w.library.selected_media()
        w.library.episode_play.click()
        self.wait(lambda: w.decoded_frames > 5)
        self.assertEqual(w.player.source().path(), "/series/demo/secret/501.mp4")
        self.assertEqual(w.playback_type, "episode")
        self.assertIn("S02 E01", w.heading.text())
        self.assertIn("/series/demo/secret/501.mp4", provider.paths)
        w.player.setPosition(4300)
        self.wait(lambda: w.player.position() >= 4300)
        w.return_button.click()
        w.navigation["history"].click()
        episode_entry = w.history_view.selected_entry()
        self.assertGreaterEqual(episode_entry.resume_ms, 4300)
        w.history_view.resume.click()
        self.wait(lambda: w.pages.currentWidget() == w.live_page and w.player.isSeekable())
        self.wait(lambda: w.player.position() >= episode_entry.resume_ms, seconds=3)
        w.player.setPosition(w.player.duration() - 500)
        self.wait(lambda: w.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia)
        w.navigation["history"].click()
        entry = w.history_view.selected_entry()
        self.assertEqual(entry.item, WatchItem.from_title(title, episode))
        self.assertTrue(entry.completed)
        self.assertEqual(entry.resume_ms, 0)
        self.assertEqual(w.history_view.resume.text(), "Play again")
        self.assertIn("S02 E01", w.history_view.entries.item(0).text())
        w.history_view.resume.click()
        self.wait(lambda: w.pages.currentWidget() == w.live_page and w.player.position() > 200)
        self.assertLess(w.player.position(), 3000)
        self.assertEqual(w.player.source().path(), "/series/demo/secret/501.mp4")

    def test_movie_resume_after_restart_and_start_over(self):
        provider = self.connect_provider()
        w = self.window
        w.navigation["movies"].click()
        self.wait(lambda: bool(w.library.titles))
        w.library.select_title(w.library.title_list.item(0))
        self.wait(lambda: not w.jobs)
        movie = w.library.selected_title
        w.library.open_button.click()
        self.wait(lambda: w.player.isSeekable() and w.player.position() > 200)
        # The first playback checkpoint must exist before the window closes.
        entry = w.find_watch_entry(WatchItem.from_title(movie))
        self.assertGreater(entry.position_ms, 0)
        w.player.setPosition(6250)
        self.wait(lambda: w.player.position() >= 6250)
        w.playback_shortcut(w.toggle_pause)
        self.wait(lambda: w.player.playbackState() == QMediaPlayer.PlaybackState.PausedState)
        saved_position = w.player.position()
        self.assertEqual(w.find_watch_entry(WatchItem.from_title(movie)).position_ms, saved_position)
        w.close()
        w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        self.window = w = MainWindow(self.path)
        w.show()
        w.load_source(provider.source)
        self.wait(lambda: w.source is not None and not w.jobs)
        w.navigation["history"].click()
        self.assertEqual(w.history_view.entries.count(), 1)
        self.assertEqual(w.history_view.selected_entry().resume_ms, saved_position)
        self.assertEqual(w.history_view.resume.text(), "Resume")
        w.history_view.resume.click()
        self.wait(lambda: w.pages.currentWidget() == w.live_page and w.player.isSeekable())
        self.wait(lambda: w.player.position() >= saved_position and w.decoded_frames > 2, seconds=4)
        self.assertLess(w.player.position(), saved_position + 1800)
        self.assertEqual(w.player.source().path(), "/movie/demo/secret/201.mp4")

        w.return_button.click()
        self.assertEqual(w.history_view.entries.count(), 1)
        w.navigation["movies"].click()
        self.wait(lambda: bool(w.library.titles) and not w.jobs)
        w.library.select_title(w.library.title_list.item(0))
        self.wait(lambda: not w.jobs)
        self.assertTrue(w.library.open_button.text().startswith("Resume at "))
        self.assertTrue(w.library.restart.isVisible())
        w.navigation["history"].click()
        w.history_view.restart.click()
        self.wait(lambda: w.pages.currentWidget() == w.live_page and w.player.position() > 200)
        self.assertLess(w.player.position(), 3000)

    def test_large_library_is_paged_and_categories_filter_all_titles(self):
        w = self.window
        titles = [Title(str(index), f"Title {index:03d}", "movies", "Even" if index % 2 == 0 else "Odd") for index in range(245)]
        w.library.set_titles(titles)
        self.assertEqual(w.library.title_list.count(), 100)
        w.library.next.click()
        self.assertEqual(w.library.title_list.count(), 100)
        w.library.next.click()
        self.assertEqual(w.library.title_list.count(), 45)
        self.assertFalse(w.library.next.isEnabled())
        w.library.categories.setCurrentText("Even")
        self.assertEqual(len(w.library.filtered), 123)
        w.library.search.setText("244")
        self.wait(lambda: w.library.title_list.count() == 1)
        self.assertIn("244", w.library.title_list.item(0).text())

    def test_four_tile_decoding_exclusive_audio_layout_and_cleanup(self):
        self.demo()
        w = self.window
        w.navigation["multiview"].click()
        self.assertTrue(w.player.source().isEmpty())
        view = w.multiview
        view.add_button.click()
        self.wait(lambda: view.tiles[0].frames > 3)
        view.tiles[1].choose.click()
        w.channel_list.setCurrentRow(1)
        view.add_button.click()
        self.wait(lambda: view.tiles[1].frames > 3)
        self.assertEqual([not tile.audio.isMuted() for tile in view.tiles], [True, False, False, False])
        view.tiles[1].listen_button.click()
        self.assertEqual([not tile.audio.isMuted() for tile in view.tiles], [False, True, False, False])
        view.layout_choice.setCurrentIndex(1)
        for index in (2, 3):
            view.tiles[index].choose.click()
            w.channel_list.setCurrentRow(index % 3)
            view.add_button.click()
        self.wait(lambda: all(tile.frames > 3 for tile in view.tiles))
        self.assertTrue(all(tile.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState for tile in view.tiles))
        self.assertEqual(sum(not tile.audio.isMuted() for tile in view.tiles), 1)
        view.layout_choice.setCurrentIndex(0)
        self.assertTrue(all(tile.player.source().isEmpty() for tile in view.tiles[2:]))
        w.navigation["movies"].click()
        self.assertTrue(all(tile.player.source().isEmpty() for tile in view.tiles))
        self.assertTrue(all(tile.channel is None for tile in view.tiles))

    def test_multiview_honors_provider_connection_allowance(self):
        self.demo()
        w = self.window
        w.source.max_connections = 1
        w.switch_section("multiview")
        w.multiview.add_button.click()
        self.wait(lambda: w.multiview.tiles[0].frames > 2)
        w.multiview.select_slot(1)
        w.multiview.add_button.click()
        self.assertTrue(w.multiview.tiles[1].player.source().isEmpty())
        self.assertIn("limit of 1", w.status.text())
        w.multiview.select_slot(0)
        w.channel_list.setCurrentRow(1)
        w.multiview.add_button.click()
        self.assertEqual(w.multiview.tiles[0].channel.name, "Field & Frame")

    def test_multiview_two_streams_decode_over_http(self):
        self.connect_provider()
        w = self.window
        w.switch_section("multiview")
        channel = w.channels[0]
        self.assertTrue(w.multiview.add_channel(channel))
        w.multiview.select_slot(1)
        self.assertTrue(w.multiview.add_channel(Channel("second", "Second", channel.url)))
        self.wait(lambda: all(tile.frames > 5 for tile in w.multiview.tiles[:2]))
        self.assertEqual(sum(not tile.audio.isMuted() for tile in w.multiview.tiles), 1)
        w.navigation["live"].click()
        self.assertTrue(all(tile.player.source().isEmpty() for tile in w.multiview.tiles))

    def test_slow_catalog_from_previous_source_cannot_replace_current_library(self):
        release_old = threading.Event()
        self.addCleanup(release_old.set)
        def load(source, kind):
            if source.username == "old":
                release_old.wait(5)
            return [Title(source.username, source.username, kind)]
        with patch("rewind.catalog.load_catalog", side_effect=load):
            self.window.install_source(Source("xtream", "https://example.com", "old", "pass"), [])
            self.window.switch_section("movies")
            self.window.install_source(Source("xtream", "https://example.com", "new", "pass"), [])
            self.window.switch_section("movies")
            self.wait(lambda: self.window.library.titles and self.window.library.titles[0].name == "new")
            release_old.set()
            self.wait(lambda: not self.window.jobs)
            self.assertEqual([title.name for title in self.window.library.titles], ["new"])

    def test_provider_logos_posters_and_series_covers_render_with_login_cookies(self):
        provider = FakeProvider(self.path, require_lume=True)
        self.addCleanup(provider.close)
        w = self.window
        w.load_source(provider.source)
        self.wait(lambda: w.source is not None and not w.jobs)
        self.wait(lambda: w.artwork.request(w.channels[0].logo_url) is not None)
        self.wait(lambda: w.channel_list.item(0).icon().pixmap(40, 40).toImage().pixelColor(15, 15).name() == "#22aa66")
        for section, color in (("movies", "#cc3355"), ("series", "#3355cc")):
            w.navigation[section].click()
            self.wait(lambda: w.library.title_list.count() == 1 and not w.jobs)
            self.wait(lambda: w.library.title_list.item(0).icon().pixmap(w.library.POSTER_SIZE)
                      .toImage().pixelColor(30, 30).name() == color)
            w.library.select_title(w.library.title_list.item(0))
            self.wait(lambda: w.library.detail_cover.pixmap().toImage().pixelColor(30, 30).name() == color)
            self.assertTrue(any(path.startswith("/art/") for path in provider.paths))
        self.assertEqual(w.library.selected_title.name, "Sample Series")

    def test_channel_logos_are_loaded_only_near_visible_rows(self):
        provider = FakeProvider(self.path)
        self.addCleanup(provider.close)
        channels = [Channel(str(index), f"Channel {index}", provider.source.address + "/live/demo/secret/10.ts",
                            logo_url=provider.source.address + f"/art/logo.png?row={index}") for index in range(300)]
        self.window.install_source(provider.source, channels)
        self.wait(lambda: len(provider.art_queries) >= 2)
        self.wait(lambda: not self.window.artwork.jobs and not self.window.artwork.pending)
        self.assertLess(len(provider.art_queries), 30)
        self.window.channel_list.scrollToBottom()
        self.wait(lambda: any(int(query.get("row", ["0"])[0]) > 280 for query in provider.art_queries))
        self.assertLess(len(provider.art_queries), 60)


if __name__ == "__main__":
    unittest.main()
