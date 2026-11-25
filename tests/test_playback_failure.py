import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_MEDIA_BACKEND', 'ffmpeg')
os.environ.setdefault('QT_AUDIO_BACKEND', 'pulseaudio')
os.environ.setdefault('QT_LOGGING_RULES', 'qt.multimedia.*=false')
os.environ.setdefault('XDG_CACHE_HOME', '/tmp/rewind-test-cache')

from PySide6.QtCore import QCoreApplication, QEvent, QUrl
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from rewind.app import MainWindow
from rewind.core import Channel, Source
from rewind.demo import create_demo


class FailedStreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name)
        create_demo(self.path)
        self.good = (self.path / 'demo.mp4').read_bytes()
        self.release = threading.Event()
        self.recovered = False
        fixture = self
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith('/denied') and not fixture.recovered:
                    self.send_response(403); self.end_headers(); return
                if self.path.startswith('/stall'):
                    self.send_response(200); self.send_header('Content-Type', 'video/mp2t'); self.end_headers()
                    fixture.release.wait(10); return
                data = b'' if self.path.startswith('/empty') else (b'not a video' * 100 if self.path.startswith('/junk') else fixture.good)
                self.send_response(200)
                self.send_header('Content-Type', 'video/mp4')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                try: self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError): pass
            def log_message(self, *_): pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        self.window = MainWindow(self.path)
        self.window.show()

    def tearDown(self):
        self.release.set()
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self.server.shutdown()
        self.server.server_close()
        self.temporary.cleanup()

    def wait(self, check, seconds=15):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.app.processEvents()
            if check(): return
            QTest.qWait(30)
        self.fail('Timed out: ' + self.window.status.text())

    def load_channels(self, path):
        w = self.window
        w.install_source(Source('m3u', self.base), [Channel('bad', 'Bad stream', self.base + path),
                                                  Channel('good', 'Working stream', self.base + '/good.mp4')])
        w.channel_list.setCurrentRow(0)
        w.play_live()

    def test_refused_stream_can_retry_without_closing_window(self):
        self.load_channels('/denied?password=PRIVATE')
        w = self.window
        self.wait(lambda: bool(w.last_error) and w.player.source().isEmpty())
        self.assertTrue(w.isVisible())
        self.assertEqual(w.pause.text(), 'Retry')
        self.assertNotIn('PRIVATE', w.status.text())
        self.recovered = True
        w.pause.click()
        self.wait(lambda: w.decoded_frames > 4)
        self.assertEqual(w.last_error, '')
        self.assertTrue(w.isVisible())

    def test_empty_or_invalid_video_can_switch_to_another_channel(self):
        for path in ('/empty', '/junk'):
            with self.subTest(path=path):
                self.load_channels(path)
                w = self.window
                self.wait(lambda: bool(w.last_error) and w.player.source().isEmpty())
                self.assertTrue(w.isVisible())
                frames = w.decoded_frames
                w.channel_list.setCurrentRow(1)
                w.play_live()
                self.wait(lambda: w.decoded_frames > frames + 4)
                self.assertEqual(w.last_error, '')

    def test_stalled_load_times_out_and_can_be_replaced(self):
        w = self.window
        w.player.LOAD_TIMEOUT = .15
        self.load_channels('/stall')
        self.wait(lambda: bool(w.last_error) and w.player.source().isEmpty())
        self.assertFalse(w.player.watchdog.isActive())
        self.assertTrue(w.isVisible())
        w.player.LOAD_TIMEOUT = 20
        w.channel_list.setCurrentRow(1)
        w.play_live()
        self.wait(lambda: w.decoded_frames > 4)

    def test_queued_failure_cleanup_cannot_stop_a_new_play_request(self):
        w = self.window
        w.player.stream_failed.connect(lambda: w.play(self.base + '/good.mp4', 'Recovered movie', True, 'movie'))
        self.load_channels('/denied')
        self.wait(lambda: w.decoded_frames > 4)
        self.assertEqual(w.playback_type, 'movie')
        self.assertFalse(w.player.source().isEmpty())
        self.assertEqual(w.last_error, '')

    def test_paused_video_does_not_trigger_stall_watchdog(self):
        w = self.window
        self.load_channels('/good.mp4')
        self.wait(lambda: w.decoded_frames > 4)
        w.player.STALL_TIMEOUT = .05
        w.toggle_pause()
        QTest.qWait(200)
        self.assertEqual(w.player.playbackState(), QMediaPlayer.PlaybackState.PausedState)
        self.assertFalse(w.player.watchdog.isActive())
        self.assertEqual(w.last_error, '')

    def test_failed_multiview_slot_releases_its_connection_allowance(self):
        w = self.window
        w.install_source(Source('m3u', self.base, max_connections=1), [])
        w.switch_section('multiview')
        self.assertTrue(w.multiview.add_channel(Channel('bad', 'Bad', self.base + '/denied')))
        self.wait(lambda: w.multiview.tiles[0].channel is None)
        self.assertTrue(w.multiview.tiles[0].player.source().isEmpty())
        self.assertTrue(w.multiview.add_channel(Channel('good', 'Good', self.base + '/good.mp4')))
        self.wait(lambda: w.multiview.tiles[0].frames > 4)


if __name__ == '__main__':
    unittest.main()
