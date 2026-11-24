"""Asynchronous artwork with bounded private disk/memory caches and lazy views."""

from __future__ import annotations

import hashlib
import os
import tempfile
import threading
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, url2pathname, urlopen

from PySide6.QtCore import QBuffer, QIODevice, QObject, QRunnable, QSize, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QColor, QIcon, QImageReader, QPainter, QPixmap

from .provider import PROVIDER_HEADERS, session_for

MAX_DOWNLOAD = 8 * 1024 * 1024
MAX_DISK = 128 * 1024 * 1024
MAX_MEMORY = 32 * 1024 * 1024
MAX_AGE = 30 * 86400
ASSETS = Path(__file__).resolve().parents[1] / "assets"


def visible_rows(view, row_height):
    if not view.isVisible() or not view.count():
        return range(0)
    from PySide6.QtCore import QPoint
    first = max(0, view.indexAt(QPoint(2, 2)).row())
    count = max(1, view.viewport().height() // row_height + 3)
    return range(first, min(view.count(), first + count))


def thumbnail(pixmap, size):
    return QIcon(pixmap.scaled(size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))


def placeholder(size, text="IMAGE"):
    pixmap = QPixmap(size)
    pixmap.fill(QColor("#202c38"))
    painter = QPainter(pixmap)
    painter.setPen(QColor("#8ca18d"))
    font = painter.font()
    font.setBold(True)
    font.setPixelSize(max(10, min(18, size.width() // 6)))
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return pixmap


def decode_image(data):
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid() or size.width() > 8192 or size.height() > 8192 or size.width() * size.height() > 40_000_000:
        return None
    if size.width() > 512 or size.height() > 768:
        reader.setScaledSize(size.scaled(QSize(512, 768), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    return None if image.isNull() else image


class DiskCache:
    def __init__(self, directory):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory.chmod(0o700)
        self.lock = threading.Lock()

    def path(self, key):
        return self.directory / (key + ".png")

    def read(self, key):
        path = self.path(key)
        try:
            if path.stat().st_size > MAX_DOWNLOAD:
                return None, 0
            image = decode_image(path.read_bytes())
            return image, path.stat().st_mtime + MAX_AGE
        except (OSError, ValueError):
            return None, 0

    def save(self, key, image):
        temporary = None
        with self.lock:
            try:
                with tempfile.NamedTemporaryFile(dir=self.directory, prefix=".artwork-", suffix=".tmp", delete=False) as file:
                    temporary = Path(file.name)
                if image.save(str(temporary), "PNG"):
                    temporary.chmod(0o600)
                    os.replace(temporary, self.path(key))
                    self.trim()
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)

    def trim(self):
        files = []
        for path in self.directory.glob("*.png"):
            try:
                stat = path.stat()
                files.append((stat.st_mtime, stat.st_size, path))
            except OSError:
                pass
        total = sum(size for _, size, _ in files)
        for _, size, path in sorted(files):
            if total <= MAX_DISK:
                break
            try:
                path.unlink()
                total -= size
            except OSError:
                pass


class ImageSignals(QObject):
    done = Signal(str, object, float)


class ImageJob(QRunnable):
    def __init__(self, key, url, disk, cancelled, session=None):
        super().__init__()
        self.key, self.url, self.disk, self.cancelled = key, url, disk, cancelled
        self.session = session
        self.signals = ImageSignals()

    def run(self):
        image, expires = None, time.time() + 300
        try:
            image, cached_until = self.disk.read(self.key)
            if image is not None and cached_until > time.time():
                expires = cached_until
            else:
                data = self.download()
                decoded = decode_image(data)
                if decoded is not None:
                    image = decoded
                    expires = time.time() + MAX_AGE
                    if not self.cancelled.is_set():
                        try:
                            self.disk.save(self.key, image)
                        except OSError:
                            pass  # Artwork can still display if disk is full.
        except Exception:
            pass  # Missing/broken pictures keep a placeholder or stale image.
        self.signals.done.emit(self.key, image, expires)

    def download(self):
        if self.cancelled.is_set():
            raise ValueError("Cancelled")
        parts = urlsplit(self.url)
        if parts.scheme == "file":
            path = Path(url2pathname(parts.path)).resolve()
            if parts.netloc or not path.is_relative_to(ASSETS) or path.stat().st_size > MAX_DOWNLOAD:
                raise ValueError("Unsupported artwork file")
            return path.read_bytes()
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError("Unsupported artwork URL")
        locked = False
        try:
            if self.session:
                while not self.cancelled.is_set():
                    if self.session.lock.acquire(timeout=.1):
                        locked = True
                        break
            if self.cancelled.is_set():
                raise ValueError("Cancelled")
            chunks, total = [], 0
            deadline = time.monotonic() + 12
            send = self.session.open if self.session else urlopen
            with send(Request(self.url, headers=PROVIDER_HEADERS), timeout=5) as response:
                length = response.headers.get("Content-Length", "")
                if length.isdigit() and int(length) > MAX_DOWNLOAD:
                    raise ValueError("Artwork too large")
                while True:
                    if self.cancelled.is_set() or time.monotonic() > deadline:
                        raise ValueError("Artwork request stopped")
                    chunk = response.read1(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_DOWNLOAD:
                        raise ValueError("Artwork too large")
                    chunks.append(chunk)
            return b"".join(chunks)
        finally:
            if locked:
                self.session.lock.release()


class ArtworkCache(QObject):
    ready = Signal(str, object)

    def __init__(self, directory, parent=None):
        super().__init__(parent)
        self.disk = DiskCache(directory)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.cancelled = threading.Event()
        self.memory, self.failures, self.pending, self.jobs = OrderedDict(), OrderedDict(), OrderedDict(), {}
        self.origins = set()
        self.memory_bytes = 0
        self.scope, self.provider_host, self.provider_session = "", "", None

    def configure_source(self, source):
        self.cancelled.set()
        self.cancelled = threading.Event()
        self.pending.clear()
        self.scope = source.key
        self.provider_host = urlsplit(source.address).hostname or ""
        self.provider_session = session_for(source) if source.kind in {"xtream", "m3u"} else None

    def request(self, url, priority=False):
        if not url or self.cancelled.is_set():
            return None
        key = hashlib.sha256((self.scope + "\0" + url).encode()).hexdigest()
        cached = self.memory.get(key)
        if cached:
            self.memory.move_to_end(key)
            if cached[1] > time.time():
                return cached[0]
        if self.failures.get(key, 0) > time.time():
            return cached[0] if cached else None
        if key not in self.jobs or self.jobs[key][0].cancelled.is_set():
            self.pending[key] = url
            if priority:
                self.pending.move_to_end(key, last=False)
            while len(self.pending) > 256:
                self.pending.popitem(last=True)
            self.drain()
        return cached[0] if cached else None

    def drain(self):
        if self.cancelled.is_set():
            return
        for key, url in list(self.pending.items()):
            if len(self.jobs) >= 3:
                break
            try:
                parts = urlsplit(url)
                origin = (parts.scheme, parts.hostname, parts.port)
            except ValueError:
                self.pending.pop(key)
                continue
            if origin in self.origins:
                continue
            self.pending.pop(key)
            session = None
            if self.provider_session and parts.scheme in {"http", "https"}:
                cookie_hosts = [cookie.domain.lstrip(".") for cookie in self.provider_session.cookies]
                if parts.hostname == self.provider_host or any(parts.hostname == host or (parts.hostname or "").endswith("." + host) for host in cookie_hosts):
                    session = self.provider_session
            job = ImageJob(key, url, self.disk, self.cancelled, session)
            job.signals.done.connect(self.finished)
            self.jobs[key] = (job, url, origin)
            self.origins.add(origin)
            self.pool.start(job)

    @Slot(str, object, float)
    def finished(self, key, image, expires):
        job, url, origin = self.jobs.pop(key)
        self.origins.discard(origin)
        if self.cancelled.is_set() or job.cancelled.is_set():
            self.drain()
            return
        if image is not None:
            pixmap = QPixmap.fromImage(image)
            if old := self.memory.pop(key, None):
                self.memory_bytes -= old[0].width() * old[0].height() * 4
            self.memory[key] = (pixmap, expires)
            self.memory_bytes += pixmap.width() * pixmap.height() * 4
            while self.memory and self.memory_bytes > MAX_MEMORY:
                _, (old, _) = self.memory.popitem(last=False)
                self.memory_bytes -= old.width() * old.height() * 4
            self.ready.emit(url, pixmap)
        else:
            self.failures[key] = time.time() + 300
            while len(self.failures) > 1024:
                self.failures.popitem(last=False)
        self.drain()

    def stop(self):
        self.cancelled.set()
        self.pending.clear()
