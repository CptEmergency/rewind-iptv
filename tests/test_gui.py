"""Headless Linux UI and real video decoding through Qt's FFmpeg backend."""

import base64
import gc
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")
os.environ.setdefault("QT_AUDIO_BACKEND", "pulseaudio")
os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")
os.environ.setdefault("XDG_CACHE_HOME", "/tmp/rewind-test-cache")

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QImage
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLineEdit, QPushButton

from rewind.app import ConnectDialog, MainWindow
from rewind.core import UTC, Source, replayable
from rewind.demo import create_demo
from rewind import provider


class FakeProvider:
    def __init__(self, directory, require_vlc=False, require_lume=False):
        self.now = datetime.now(UTC).replace(microsecond=0)
        self.archive_start = self.now - timedelta(hours=71)
        self.paths = []
        self.agents = []
        self.cookies = []
        self.art_queries = []
        def picture(width, height, color):
            image = QImage(width, height, QImage.Format.Format_RGB32)
            image.fill(QColor(color))
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            image.save(buffer, "PNG")
            return bytes(buffer.data())
        self.logo_data = picture(40, 40, "#22aa66")
        self.movie_art = picture(80, 120, "#cc3355")
        self.series_art = picture(80, 120, "#3355cc")
        _, channels, _ = create_demo(directory)
        self.ts = directory / "stream.ts"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(directory / "demo.mp4"),
                        "-c", "copy", "-f", "mpegts", str(self.ts)], check=True, capture_output=True)
        fixture = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                parts = urlsplit(self.path)
                fixture.paths.append(parts.path)
                fixture.agents.append(self.headers.get("User-Agent", ""))
                fixture.cookies.append(self.headers.get("Cookie", ""))
                if require_lume:
                    if self.headers.get("User-Agent") != "VLC/3.0.20 LibVLC/3.0.20":
                        self.send_response(512)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    is_auth = parts.path == "/player_api.php" and not parse_qs(parts.query).get("action")
                    if not is_auth and self.headers.get("Cookie") != "provider_session=valid":
                        self.send_response(885)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                if require_vlc and not parts.path.startswith(("/live/", "/timeshift/")) and not self.headers.get("User-Agent", "").startswith("VLC/"):
                    self.send_response(512)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if parts.path == "/playlist.m3u":
                    body = f'#EXTM3U\n#EXTINF:-1 tvg-id="test" tvg-logo="/art/logo.png" group-title="News",M3U Network Test\nhttp://127.0.0.1:{fixture.server.server_port}/live/demo/secret/10.ts\n'
                    return self.send_bytes(body.encode(), "audio/x-mpegurl")
                if parts.path == "/blocked.m3u":
                    self.send_response(403)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if parts.path.startswith("/art/"):
                    fixture.art_queries.append(parse_qs(parts.query))
                    data = fixture.logo_data if parts.path == "/art/logo.png" else fixture.movie_art if parts.path == "/art/movie.png" else fixture.series_art
                    return self.send_bytes(data, "image/png")
                if parts.path == "/player_api.php":
                    query = parse_qs(parts.query)
                    if query.get("username") != ["demo"] or query.get("password") != ["secret"]:
                        return self.send_json({"user_info": {"auth": 0}})
                    action = query.get("action", [""])[0]
                    if action == "get_live_categories":
                        return self.send_json([{"category_id": "1", "category_name": "Test channels"}])
                    if action == "get_live_streams":
                        return self.send_json([{"stream_id": 10, "name": "Archive Test", "epg_channel_id": "test",
                                                "category_id": "1", "tv_archive": 1, "tv_archive_duration": 3,
                                                "stream_icon": fixture.source.address + "/art/logo.png"}])
                    if action == "get_vod_categories":
                        return self.send_json([{"category_id": "10", "category_name": "Cinema"}])
                    if action == "get_vod_streams":
                        return self.send_json([{"stream_id": 201, "name": "Sample Film", "category_id": "10", "container_extension": "mp4", "year": "2026", "plot": "A sample movie.", "stream_icon": "/art/movie.png"}])
                    if action == "get_vod_info":
                        return self.send_json({"info": {"description": "A longer movie synopsis from the provider.",
                            "actors": [{"name": "Alex River"}, {"name": "Jamie Reed"}], "rating": "8.4"},
                            "movie_data": {"container_extension": "mp4"}})
                    if action == "get_series_categories":
                        return self.send_json([{"category_id": "20", "category_name": "Drama"}])
                    if action == "get_series":
                        return self.send_json([{"series_id": 301, "name": "Sample Series", "category_id": "20", "plot": "A sample series.", "cover": "/art/series.png"}])
                    if action == "get_series_info":
                        return self.send_json({"info": {"plot": "The series synopsis.", "cast": "Casey Park", "rating_5based": 3.9}, "episodes": {
                            "2": [{"id": 501, "episode_num": 1, "title": "Season Two", "container_extension": "mp4"}],
                            "1": [{"id": 402, "episode_num": 2, "title": "Second Episode", "container_extension": "mp4"},
                                  {"id": 401, "episode_num": 1, "title": "Pilot", "container_extension": "mp4"}],
                        }})
                    if action == "get_simple_data_table":
                        return self.send_json({"epg_listings": [{"start_timestamp": int(fixture.archive_start.timestamp()),
                            "stop_timestamp": int((fixture.archive_start + timedelta(hours=1)).timestamp()),
                            "title": base64.b64encode(b"Provider archive history").decode()}]})
                    return self.send_json({"user_info": {"auth": 1, "max_connections": "4"}, "server_info": {"timezone": "UTC"}}, cookie=require_lume)
                if parts.path == "/xmltv.php":
                    end = fixture.archive_start + timedelta(hours=1)
                    xml = f'<tv><programme channel="test" start="{fixture.archive_start:%Y%m%d%H%M%S} +0000" stop="{end:%Y%m%d%H%M%S} +0000"><title>Three-day archive test</title></programme></tv>'
                    return self.send_bytes(xml.encode(), "application/xml")
                if parts.path.startswith("/live/") or parts.path.startswith("/timeshift/"):
                    return self.send_bytes(fixture.ts.read_bytes(), "video/mp2t")
                if parts.path.startswith(("/movie/", "/series/")):
                    return self.send_bytes((directory / "demo.mp4").read_bytes(), "video/mp4", seekable=True)
                self.send_error(404)

            def send_json(self, value, cookie=False):
                self.send_bytes(json.dumps(value).encode(), "application/json", cookie=cookie)

            def send_bytes(self, value, content_type, cookie=False, seekable=False):
                content_range = None
                if seekable and (requested := self.headers.get("Range", "")).startswith("bytes="):
                    first, last = requested[6:].split("-", 1)
                    start = int(first)
                    end = min(int(last), len(value) - 1) if last else len(value) - 1
                    if start > end:
                        self.send_error(416)
                        return
                    content_range = f"bytes {start}-{end}/{len(value)}"
                    value = value[start:end + 1]
                self.send_response(206 if content_range else 200)
                if seekable:
                    self.send_header("Accept-Ranges", "bytes")
                if content_range:
                    self.send_header("Content-Range", content_range)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(value)))
                if cookie:
                    self.send_header("Set-Cookie", "provider_session=valid; Path=/; HttpOnly")
                self.end_headers()
                try:
                    self.wfile.write(value)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.source = Source("xtream", f"http://127.0.0.1:{self.server.server_port}", "demo", "secret")

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)


class PlayerIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="rewind-ui-")
        self.path = Path(self.directory.name)
        self.window = MainWindow(self.path)
        self.window.show()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        gc.collect()
        self.directory.cleanup()

    def wait(self, predicate, seconds=20):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            QTest.qWait(40)
        self.fail(f"Timed out. UI status: {self.window.status.text()}; media error: {self.window.last_error}")

    def test_demo_video_replay_controls_and_three_day_browsing(self):
        w = self.window
        w.load_demo()
        self.wait(lambda: len(w.channels) == 3 and w.decoded_frames > 5)
        self.assertGreater(w.player.position(), 0)
        QTest.mouseClick(w.day_buttons[0][1], Qt.MouseButton.LeftButton)
        self.assertEqual(w.selected_date, datetime.now().date() - timedelta(days=3))
        self.assertEqual(w.programmes.count(), 24)
        index = next(i for i in range(w.programmes.count())
                     if replayable(w.selected_channel, w.programmes.item(i).data(Qt.ItemDataRole.UserRole), datetime.now(UTC)))
        w.programmes.setCurrentRow(index)
        frames = w.decoded_frames
        QTest.mouseClick(w.watch, Qt.MouseButton.LeftButton)
        self.wait(lambda: w.is_archive and w.decoded_frames > frames + 5 and w.player.position() > 250)
        self.assertTrue(w.seek.isEnabled())
        QTest.mouseClick(w.pause, Qt.MouseButton.LeftButton)
        self.assertEqual(w.player.playbackState(), QMediaPlayer.PlaybackState.PausedState)
        QTest.mouseClick(w.pause, Qt.MouseButton.LeftButton)
        QTest.mouseClick(w.seek, Qt.MouseButton.LeftButton, pos=w.seek.rect().center())
        self.wait(lambda: w.player.position() >= 4500)
        w.volume.setValue(25)
        self.assertAlmostEqual(w.audio.volume(), .25, places=2)
        fullscreen = w.findChild(QPushButton, "fullscreen")
        QTest.mouseClick(fullscreen, Qt.MouseButton.LeftButton)
        self.assertTrue(w.video.isFullScreen())
        self.assertFalse(w.isFullScreen())
        QTest.mouseClick(fullscreen, Qt.MouseButton.LeftButton)
        self.assertFalse(w.video.isFullScreen())
        if path := os.environ.get("REWIND_SCREENSHOT"):
            w.set_day(datetime.now().date() - timedelta(days=1))
            w.programmes.setCurrentRow(12)
            frames = w.decoded_frames
            self.wait(lambda: w.decoded_frames > frames + 5)
            self.app.processEvents()
            shot = (w.screen().grabWindow(w.winId()) if os.environ.get("QT_QPA_PLATFORM") == "xcb"
                    else w.grab())
            self.assertTrue(shot.save(path))
        self.assertEqual(w.last_error, "")

    def test_search_and_live_only_channel_disable_replays(self):
        w = self.window
        w.load_demo()
        self.wait(lambda: len(w.channels) == 3)
        w.search.setText("studio")
        self.assertEqual(w.channel_list.count(), 1)
        w.set_day(datetime.now().date() - timedelta(days=1))
        w.programmes.setCurrentRow(12)
        self.assertFalse(w.watch.isEnabled())
        w.search.setText("no-match")
        self.assertEqual(w.channel_list.count(), 0)
        self.assertEqual(w.programmes.count(), 0)
        self.assertFalse(w.live_button.isEnabled())

    def test_save_login_reconnects_after_restart_and_prefills_dialog(self):
        fixture = FakeProvider(self.path)
        self.addCleanup(fixture.close)
        w = self.window
        w.load_source(fixture.source, remember=False)
        self.wait(lambda: bool(w.channels) and not w.jobs)
        self.assertFalse((self.path / "source.json").exists())
        self.assertTrue(w.save_login_button.isEnabled())
        w.save_login_button.click()
        self.assertTrue((self.path / "source.json").exists())
        self.assertEqual(w.save_login_button.text(), "Login saved")
        self.assertNotIn("secret", w.status.text())
        w.close()
        w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.window = w = MainWindow(self.path)
        w.show()
        w.restore_source()
        self.wait(lambda: bool(w.channels) and not w.jobs)
        self.assertEqual(w.source.username, "demo")
        self.assertEqual(w.source.password, "secret")
        def inspect_dialog(dialog):
            self.assertEqual(dialog.server.text(), fixture.source.address)
            self.assertEqual(dialog.username.text(), "demo")
            self.assertEqual(dialog.password.text(), "secret")
            self.assertEqual(dialog.password.echoMode(), QLineEdit.EchoMode.Password)
            self.assertTrue(dialog.remember.isChecked())
            return 0
        with patch("rewind.app.ConnectDialog.exec", new=inspect_dialog):
            w.connect_source()
        w.forget_source()
        self.assertFalse((self.path / "source.json").exists())
        self.assertTrue(w.save_login_button.isEnabled())
        self.assertFalse(w.remember_login)

    def test_failed_connection_keeps_saved_login_and_the_retry_fields(self):
        fixture = FakeProvider(self.path)
        self.addCleanup(fixture.close)
        w = self.window
        w.load_source(fixture.source, remember=True)
        self.wait(lambda: bool(w.channels) and not w.jobs)
        previous = (self.path / "source.json").read_bytes()
        failed = Source("m3u", fixture.source.address + "/blocked.m3u?password=PRIVATE")
        w.load_source(failed, remember=True)
        self.wait(lambda: bool(w.last_connection_error) and not w.jobs)
        self.assertEqual((self.path / "source.json").read_bytes(), previous)
        w.connection_notice.accept()
        def inspect_dialog(dialog):
            self.assertEqual(dialog.tabs.currentIndex(), 1)
            self.assertEqual(dialog.playlist.text(), failed.address)
            self.assertTrue(dialog.remember.isChecked())
            return 0
        with patch("rewind.app.ConnectDialog.exec", new=inspect_dialog):
            w.connect_source()

    def test_save_login_failure_leaves_retry_available(self):
        fixture = FakeProvider(self.path)
        self.addCleanup(fixture.close)
        w = self.window
        w.load_source(fixture.source)
        self.wait(lambda: bool(w.channels) and not w.jobs)
        with patch("rewind.app.save_source", side_effect=OSError("full disk")):
            w.save_login_button.click()
        self.assertFalse((self.path / "source.json").exists())
        self.assertTrue(w.save_login_button.isEnabled())
        self.assertIn("could not be saved", w.status.text())
        w.save_login_button.click()
        self.assertTrue((self.path / "source.json").exists())

    def test_fullscreen_decoding_escape_double_click_and_keyboard_controls(self):
        w = self.window
        w.load_demo()
        self.wait(lambda: w.decoded_frames > 4)
        source = w.player.source()
        frames = w.decoded_frames
        w.toggle_fullscreen()
        self.wait(lambda: w.video.isFullScreen() and w.decoded_frames > frames + 3)
        self.assertFalse(w.isFullScreen())
        self.assertTrue(w.video.exit_button.isVisible())
        self.assertEqual(w.player.source(), source)
        QTest.keyClick(w.video, Qt.Key.Key_Space)
        self.assertEqual(w.player.playbackState(), QMediaPlayer.PlaybackState.PausedState)
        QTest.keyClick(w.video, Qt.Key.Key_Space)
        self.assertEqual(w.player.playbackState(), QMediaPlayer.PlaybackState.PlayingState)
        volume = w.volume.value()
        QTest.keyClick(w.video, Qt.Key.Key_Up)
        self.assertEqual(w.volume.value(), volume + 5)
        QTest.keyClick(w.video, Qt.Key.Key_Escape)
        self.assertFalse(w.video.isFullScreen())
        self.assertFalse(w.video.exit_button.isVisible())
        QTest.mouseDClick(w.video, Qt.MouseButton.LeftButton)
        self.assertTrue(w.video.isFullScreen())
        w.video.exit_button.click()
        self.assertFalse(w.video.isFullScreen())
        self.assertEqual(w.player.source(), source)
        w.toggle_fullscreen()
        w.switch_section("movies")
        self.assertFalse(w.video.isFullScreen())

    def test_search_fields_accept_f_and_spaces_without_player_shortcuts(self):
        w = self.window
        w.load_demo()
        self.wait(lambda: w.decoded_frames > 4)
        w.search.setFocus()
        QTest.keyClicks(w.search, "field frame")
        self.assertEqual(w.search.text(), "field frame")
        self.assertFalse(w.video.isFullScreen())
        self.assertEqual(w.player.playbackState(), QMediaPlayer.PlaybackState.PlayingState)

    def test_expand_video_keeps_the_window_and_stream_and_restores_the_layout(self):
        w = self.window
        w.resize(1240, 880)
        w.load_demo()
        self.wait(lambda: w.decoded_frames > 4)
        source = w.player.source()
        window_size = w.size()
        video_size = w.video.size()
        splitter_sizes = w.live_page.sizes()
        frames = w.decoded_frames

        w.expand_video_button.click()
        self.wait(lambda: w.decoded_frames > frames + 3)
        self.assertEqual(w.size(), window_size)
        self.assertFalse(w.video.isFullScreen())
        self.assertGreater(w.video.width(), video_size.width())
        self.assertGreater(w.video.height(), video_size.height())
        self.assertTrue(w.sidebar.isHidden())
        self.assertTrue(w.guide_panel.isHidden())
        self.assertTrue(w.pause.isVisible())
        self.assertEqual(w.player.source(), source)

        w.findChild(QPushButton, "fullscreen").click()
        self.assertTrue(w.video.isFullScreen())
        QTest.keyClick(w.video, Qt.Key.Key_Escape)
        self.assertFalse(w.video.isFullScreen())
        self.assertTrue(w.video_expanded)
        w.expand_video_button.click()
        self.app.processEvents()
        self.assertTrue(w.sidebar.isVisible())
        self.assertTrue(w.guide_panel.isVisible())
        self.assertEqual(w.live_page.sizes(), splitter_sizes)
        self.assertEqual(w.player.source(), source)

    def test_window_layout_moves_resizes_and_remembers_the_panels(self):
        w = self.window
        w.resize(1240, 880)
        w.load_demo()
        self.wait(lambda: w.decoded_frames > 4)
        source = w.player.source()
        default_width = w.sidebar.width()
        default_guide_height = w.guide_panel.height()

        def drag(splitter, offset):
            handle = splitter.handle(1)
            start = handle.rect().center()
            QTest.mousePress(handle, Qt.MouseButton.LeftButton, pos=start)
            QTest.mouseMove(handle, start + offset)
            QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, pos=start + offset)
            self.app.processEvents()

        drag(w.window_splitter, QPoint(80, 0))
        drag(w.live_page, QPoint(0, 60))
        sidebar_width = w.sidebar.width()
        guide_height = w.guide_panel.height()
        self.assertGreater(sidebar_width, default_width)
        self.assertLess(guide_height, default_guide_height)
        frames = w.decoded_frames
        for option in w.layout_options:
            option.trigger()
        self.wait(lambda: w.decoded_frames > frames + 4)
        self.assertGreater(w.sidebar.x(), w.window_splitter.widget(0).x())
        self.assertEqual(w.video_layout.indexOf(w.controls_bar), 0)
        self.assertEqual(w.live_page.indexOf(w.guide_panel), 0)
        self.assertEqual(w.sidebar.width(), sidebar_width)
        self.assertEqual(w.guide_panel.height(), guide_height)
        self.assertEqual(w.player.source(), source)

        # Hiding the panels for an expanded view should preserve their layout.
        w.expand_video_button.click()
        w.expand_video_button.click()
        self.app.processEvents()
        self.assertEqual(w.sidebar.width(), sidebar_width)
        self.assertEqual(w.guide_panel.height(), guide_height)

        w.close()
        w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.window = w = MainWindow(self.path)
        w.resize(1240, 880)
        w.show()
        self.app.processEvents()
        self.assertTrue(all(option.isChecked() for option in w.layout_options))
        self.assertEqual(w.window_splitter.indexOf(w.sidebar), 1)
        self.assertEqual(w.video_layout.indexOf(w.controls_bar), 0)
        self.assertEqual(w.live_page.indexOf(w.guide_panel), 0)
        self.assertAlmostEqual(w.sidebar.width(), sidebar_width, delta=2)
        self.assertAlmostEqual(w.guide_panel.height(), guide_height, delta=5)

        w.reset_layout()
        self.app.processEvents()
        self.assertFalse(any(option.isChecked() for option in w.layout_options))
        self.assertEqual(w.window_splitter.indexOf(w.sidebar), 0)
        self.assertEqual(w.video_layout.indexOf(w.controls_bar), 1)
        self.assertEqual(w.live_page.indexOf(w.guide_panel), 1)
        self.assertEqual(w.sidebar.width(), default_width)

    def test_xtream_connect_guide_and_archive_decode_over_http(self):
        fixture = FakeProvider(self.path)
        self.addCleanup(fixture.close)
        w = self.window
        w.load_source(fixture.source, remember=True)
        self.wait(lambda: bool(w.channels) and not w.jobs)
        self.assertEqual(w.channels[0].name, "Archive Test")
        saved = self.path / "source.json"
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("secret", w.status.text())
        w.set_day(fixture.archive_start.astimezone().date())
        self.assertEqual(w.programmes.count(), 1)
        w.programmes.setCurrentRow(0)
        QTest.mouseClick(w.watch, Qt.MouseButton.LeftButton)
        self.wait(lambda: w.decoded_frames > 8 and w.player.position() > 300)
        expected = f"/timeshift/demo/secret/60/{fixture.archive_start:%Y-%m-%d:%H-%M}/10.ts"
        self.assertIn(expected, fixture.paths)
        self.assertTrue(w.is_archive)
        self.assertEqual(w.last_error, "")
        self.assertEqual(provider.archive_guide(fixture.source, w.channels[0], w.store), 1)
        w.render_guide()
        self.assertIn("Provider archive history", w.programmes.item(0).text())
        w.forget_source()
        self.assertFalse(saved.exists())

    def test_catchup_timeline_previews_and_reopens_the_archive_at_the_selected_time(self):
        fixture = FakeProvider(self.path)
        self.addCleanup(fixture.close)
        fixture.archive_start = fixture.archive_start.replace(second=0)
        w = self.window
        w.load_source(fixture.source)
        self.wait(lambda: bool(w.channels) and not w.jobs)
        w.set_day(fixture.archive_start.astimezone().date())
        w.programmes.setCurrentRow(0)
        w.watch.click()
        self.wait(lambda: w.decoded_frames > 8 and w.player.position() > 300)
        self.assertEqual(w.seek.maximum(), 3600000)
        self.assertTrue(w.seek.isEnabled())

        # This provider serves a linear MPEG-TS response. No second archive
        # request should be made until the user commits the scrub position.
        initial_source = w.player.source()
        center = w.seek.rect().center()
        QTest.mousePress(w.seek, Qt.MouseButton.LeftButton, pos=center)
        target = QPoint(w.seek.width() * 2 // 3, center.y())
        QTest.mouseMove(w.seek, target)
        minutes = w.seek.sliderPosition() // 60000
        self.assertGreater(minutes, 30)
        shifted = fixture.archive_start + timedelta(minutes=minutes)
        self.assertEqual(w.time_label.text(), f"{shifted.astimezone():%H:%M:%S} · {minutes}:00")
        self.assertEqual(w.player.source(), initial_source)

        frames = w.decoded_frames
        QTest.mouseRelease(w.seek, Qt.MouseButton.LeftButton, pos=target)
        expected = f"/timeshift/demo/secret/{60 - minutes}/{shifted:%Y-%m-%d:%H-%M}/10.ts"
        self.wait(lambda: expected in fixture.paths and w.decoded_frames > frames + 6)
        self.assertGreaterEqual(w.seek.value(), minutes * 60000)
        self.assertLess(w.seek.value(), (minutes + 1) * 60000)
        self.assertEqual(w.seek.maximum(), 3600000)

        w.pause.click()
        QTest.keyClick(w.seek, Qt.Key.Key_Home)
        self.assertEqual(w.player.source(), initial_source)
        self.assertEqual(w.seek.value(), 0)
        self.assertNotEqual(w.player.playbackState(), QMediaPlayer.PlaybackState.PlayingState)
        w.pause.click()
        frames = w.decoded_frames
        self.wait(lambda: w.decoded_frames > frames + 6 and w.player.position() > 0)
        self.assertLess(w.seek.value(), 60000)
        self.assertEqual(w.last_error, "")

    def test_connect_dialog_loads_m3u_channels_over_http(self):
        fixture = FakeProvider(self.path)
        self.addCleanup(fixture.close)
        w = self.window
        def fill_dialog():
            dialog = QApplication.activeModalWidget()
            self.assertIsInstance(dialog, ConnectDialog)
            dialog.tabs.setCurrentIndex(1)
            dialog.playlist.setText(fixture.source.address + "/playlist.m3u")
            buttons = dialog.findChild(QDialogButtonBox)
            QTest.mouseClick(buttons.button(QDialogButtonBox.StandardButton.Ok), Qt.MouseButton.LeftButton)
        QTimer.singleShot(100, fill_dialog)
        QTest.mouseClick(w.connect_button, Qt.MouseButton.LeftButton)
        self.wait(lambda: w.source is not None and not w.jobs)
        self.assertEqual(w.channel_list.count(), 1)
        self.assertEqual(w.channels[0].name, "M3U Network Test")
        self.assertIn("Connected", w.connection_label.text())
        self.assertFalse(w.connection_progress.isVisible())
        QTest.mouseClick(w.live_button, Qt.MouseButton.LeftButton)
        self.wait(lambda: w.decoded_frames > 5)

    def test_rejected_connection_has_visible_feedback_and_preserves_channels(self):
        fixture = FakeProvider(self.path)
        self.addCleanup(fixture.close)
        w = self.window
        w.load_source(fixture.source)
        self.wait(lambda: bool(w.channels) and not w.jobs)
        previous = w.channels[0].name
        w.load_source(Source("m3u", fixture.source.address + "/blocked.m3u?password=PRIVATE"))
        self.assertTrue(w.connection_progress.isVisible())
        self.assertFalse(w.connect_button.isEnabled())
        self.wait(lambda: bool(w.last_connection_error))
        self.assertIn("403", w.last_connection_error)
        self.assertNotIn("PRIVATE", w.last_connection_error)
        self.assertTrue(w.connection_notice.isVisible())
        self.assertTrue(w.connection_label.isVisible())
        self.assertTrue(w.connect_button.isEnabled())
        self.assertFalse(w.connection_progress.isVisible())
        self.assertEqual(w.channels[0].name, previous)
        w.connection_notice.accept()

    def test_server_rejecting_old_headers_with_512_loads_with_vlc_compatibility(self):
        fixture = FakeProvider(self.path, require_vlc=True)
        self.addCleanup(fixture.close)
        # Reproduce a provider that rejects Rewind's original client header.
        with patch.dict(provider.PROVIDER_HEADERS, {"User-Agent": "RewindIPTV/0.1"}):
            with self.assertRaisesRegex(provider.ProviderError, "512"):
                provider.load_channels(fixture.source)
        fixture.agents.clear()
        self.window.load_source(fixture.source)
        self.wait(lambda: bool(self.window.channels) and not self.window.jobs)
        self.assertEqual(self.window.channels[0].name, "Archive Test")
        self.assertEqual(self.window.last_connection_error, "")
        self.assertTrue(fixture.agents)
        self.assertTrue(all(agent.startswith("VLC/") for agent in fixture.agents))
        self.assertIn("/xmltv.php", fixture.paths)
        # The same compatibility header is used for direct M3U downloads.
        channels, _ = provider.load_channels(Source("m3u", fixture.source.address + "/playlist.m3u"))
        self.assertEqual(channels[0].name, "M3U Network Test")

    def test_lume_header_and_login_cookie_are_kept_for_lists_and_guide(self):
        fixture = FakeProvider(self.path, require_lume=True)
        self.addCleanup(fixture.close)
        # Matching just the client name is insufficient without the cookie.
        with self.assertRaisesRegex(provider.ProviderError, "885"):
            provider.request(fixture.source.address + "/player_api.php?username=demo&password=secret&action=get_live_streams")
        self.window.load_source(fixture.source)
        self.wait(lambda: bool(self.window.channels) and not self.window.jobs)
        self.assertEqual(self.window.channels[0].name, "Archive Test")
        self.assertEqual(self.window.last_connection_error, "")
        self.assertIn("/xmltv.php", fixture.paths)
        self.assertTrue(any(cookie == "provider_session=valid" for cookie in fixture.cookies))
        self.assertEqual(provider.archive_guide(fixture.source, self.window.channels[0], self.window.store), 1)
        self.assertEqual(fixture.cookies[-1], "provider_session=valid")

    def test_pasted_xtream_username_whitespace_does_not_break_login(self):
        fixture = FakeProvider(self.path)
        self.addCleanup(fixture.close)
        dialog = ConnectDialog(self.window)
        dialog.server.setText(fixture.source.address)
        dialog.username.setText(" \t demo\u00a0 ")
        dialog.password.setText("secret")
        source = dialog.source()
        self.assertEqual(source.username, "demo")
        self.window.load_source(source)
        self.wait(lambda: bool(self.window.channels) and not self.window.jobs)
        self.assertEqual(self.window.channels[0].name, "Archive Test")
        self.assertEqual(self.window.last_connection_error, "")


if __name__ == "__main__":
    unittest.main()
