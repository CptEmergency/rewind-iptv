import hashlib
import os
import tempfile
import threading
import time
import unittest
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_AUDIO_BACKEND", "pulseaudio")
os.environ.setdefault("XDG_CACHE_HOME", "/tmp/rewind-test-cache")

from PySide6.QtCore import QBuffer, QIODevice, QThread
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from rewind.artwork import ArtworkCache, decode_image
from rewind.core import Source, image_url, parse_m3u


def png(color):
    image = QImage(32, 48, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


class ArtworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.counts = Counter()
        cls.color = "#cc3344"
        cls.slow_started = threading.Event()
        owner = cls
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                owner.counts[self.path] += 1
                body = png(owner.color)
                if self.path.startswith("/slow"):
                    owner.slow_started.set()
                    time.sleep(.2)
                if self.path.startswith("/bad"):
                    body = b"not an image"
                self.send_response(200)
                self.send_header("Content-Length", str(9 * 1024 * 1024 if self.path.startswith("/huge") else len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="rewind-artwork-")
        self.path = Path(self.directory.name)
        self.managers = []
        self.counts.clear()
        type(self).color = "#cc3344"
        self.slow_started.clear()
        self.cache = self.manager()

    def manager(self):
        manager = ArtworkCache(self.path / "artwork")
        self.managers.append(manager)
        return manager

    def tearDown(self):
        for manager in self.managers:
            manager.stop()
            manager.pool.waitForDone(7000)
        self.app.processEvents()
        self.directory.cleanup()

    def url(self, path):
        return f"http://127.0.0.1:{self.server.server_port}/{path}"

    def wait(self, condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            self.app.processEvents()
            if condition():
                return
            QTest.qWait(20)
        self.fail("Artwork did not finish loading")

    def test_http_artwork_deduplicates_and_caches_privately(self):
        url = self.url("poster.png?token=PRIVATE")
        threads = []
        self.cache.ready.connect(lambda *_: threads.append(QThread.currentThread()))
        self.assertIsNone(self.cache.request(url))
        self.cache.request(url)
        self.wait(lambda: self.cache.request(url) is not None)
        pixmap = self.cache.request(url)
        self.assertEqual((pixmap.width(), pixmap.height()), (32, 48))
        self.assertEqual(pixmap.toImage().pixelColor(0, 0).name(), "#cc3344")
        self.assertEqual(self.counts["/poster.png?token=PRIVATE"], 1)
        self.assertEqual(threads, [self.app.thread()])
        files = list((self.path / "artwork").glob("*.png"))
        self.assertEqual(len(files), 1)
        self.assertEqual(len(files[0].stem), 64)
        self.assertNotIn("PRIVATE", files[0].name)
        self.assertEqual(files[0].stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.path / "artwork").stat().st_mode & 0o777, 0o700)

    def test_disk_cache_is_reused_after_restart(self):
        url = self.url("cached.png")
        self.cache.request(url)
        self.wait(lambda: self.cache.request(url) is not None)
        other = self.manager()
        other.request(url)
        self.wait(lambda: other.request(url) is not None)
        self.assertEqual(self.counts["/cached.png"], 1)

    def test_missing_or_oversized_artwork_is_not_retried_repeatedly(self):
        for path in ("bad.img", "huge.png"):
            url = self.url(path)
            self.cache.request(url)
            self.wait(lambda: not self.cache.jobs)
            for _ in range(5):
                self.assertIsNone(self.cache.request(url))
            self.assertEqual(self.counts["/" + path], 1)

    def test_memory_budget_evicts_older_images(self):
        with patch("rewind.artwork.MAX_MEMORY", 8 * 1024):
            first, second = self.url("first.png"), self.url("second.png")
            self.cache.request(first)
            self.wait(lambda: self.cache.request(first) is not None)
            self.cache.request(second)
            self.wait(lambda: not self.cache.jobs)
            self.assertLessEqual(self.cache.memory_bytes, 8 * 1024)
            self.assertEqual(len(self.cache.memory), 1)

    def test_disk_budget_removes_older_files(self):
        with patch("rewind.artwork.MAX_DISK", 180):
            self.cache.request(self.url("one.png"))
            self.wait(lambda: not self.cache.jobs)
            self.cache.request(self.url("two.png"))
            self.wait(lambda: not self.cache.jobs)
            self.assertLessEqual(sum(path.stat().st_size for path in (self.path / "artwork").glob("*.png")), 180)

    def test_source_changes_isolate_cached_artwork(self):
        url = self.url("account.png")
        self.cache.configure_source(Source("xtream", self.url(""), "first", "pass"))
        self.cache.request(url)
        self.wait(lambda: self.cache.request(url) is not None)
        type(self).color = "#3366cc"
        self.cache.configure_source(Source("xtream", self.url(""), "second", "pass"))
        self.cache.request(url)
        self.wait(lambda: self.cache.request(url) is not None)
        self.assertEqual(self.cache.request(url).toImage().pixelColor(0, 0).name(), "#3366cc")
        self.assertEqual(self.counts["/account.png"], 2)

    def test_reconnect_during_image_request_does_not_publish_cancelled_result(self):
        source = Source("xtream", self.url(""), "same", "pass")
        url = self.url("slow.png")
        self.cache.configure_source(source)
        seen = []
        self.cache.ready.connect(lambda *args: seen.append(args))
        self.cache.request(url)
        self.wait(self.slow_started.is_set)
        self.cache.configure_source(source)
        self.cache.request(url)
        self.wait(lambda: self.cache.request(url) is not None)
        self.assertEqual(len(seen), 1)

    def test_arbitrary_local_files_and_huge_images_are_rejected(self):
        secret = self.path / "private.png"
        secret.write_bytes(png("#000000"))
        self.cache.request(secret.as_uri())
        self.wait(lambda: not self.cache.jobs)
        self.assertIsNone(self.cache.request(secret.as_uri()))
        self.assertIsNone(decode_image(b'<svg xmlns="http://www.w3.org/2000/svg" width="100000" height="100000"/>'))


class ArtworkMetadataTests(unittest.TestCase):
    def test_spaces_unicode_and_already_encoded_urls(self):
        self.assertEqual(image_url("/logos/Sky Sports é.png", "https://example.com"),
                         "https://example.com/logos/Sky%20Sports%20%C3%A9.png")
        self.assertEqual(image_url("https://example.com/logos/Sky%20Sports.png"),
                         "https://example.com/logos/Sky%20Sports.png")
        self.assertEqual(image_url("https://example.com:invalid/logo.png"), "")

    def test_relative_m3u_logo_and_html_entities(self):
        channels, _ = parse_m3u('#EXTM3U\n#EXTINF:-1 tvg-logo="images/logo.png?a=1&amp;b=2",News\nhttps://example.com/live.ts',
                                "https://example.com/tv/playlist.m3u?username=PRIVATE")
        self.assertEqual(channels[0].logo_url, "https://example.com/tv/images/logo.png?a=1&b=2")

    def test_invalid_primary_artwork_falls_back_without_injecting_credentials(self):
        url = image_url(["null", "/covers/movie.jpg"], "https://example.com/tv?password=PRIVATE")
        self.assertEqual(url, "https://example.com/covers/movie.jpg")
        self.assertEqual(image_url("file:///etc/passwd", "https://example.com"), "")


if __name__ == "__main__":
    unittest.main()
