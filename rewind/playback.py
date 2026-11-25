"""Release failed streams outside backend callbacks and bound stalled loading."""

import time

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtMultimedia import QMediaPlayer


class StreamPlayer(QMediaPlayer):
    stream_failed = Signal()
    failure_released = Signal()
    LOAD_TIMEOUT = 20
    STALL_TIMEOUT = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.generation = 0
        self.failed_generation = -1
        self.failed = False
        self.had_activity = False
        self.last_activity = time.monotonic()
        self.sink = None
        self.watchdog = QTimer(self)
        self.watchdog.setInterval(1000)
        self.watchdog.timeout.connect(self.check_progress)
        self.failure_timer = QTimer(self)
        self.failure_timer.setSingleShot(True)
        self.failure_timer.timeout.connect(self.release_failure)
        self.errorOccurred.connect(self.backend_error)
        self.positionChanged.connect(lambda value: self.note_activity() if value > 0 else None)
        self.mediaStatusChanged.connect(self.status_changed)

    def setSource(self, source):
        self.generation += 1
        self.watchdog.stop()
        self.failure_timer.stop()
        self.failed = False
        self.had_activity = False
        self.last_activity = time.monotonic()
        super().setSource(source)

    def setVideoOutput(self, output):
        if self.sink is not None:
            self.sink.videoFrameChanged.disconnect(self.video_frame)
        super().setVideoOutput(output)
        self.sink = self.videoSink()
        if self.sink is not None:
            self.sink.videoFrameChanged.connect(self.video_frame)

    def play(self):
        self.last_activity = time.monotonic()
        if not self.source().isEmpty() and not self.failed:
            self.watchdog.start()
        super().play()

    def pause(self):
        self.watchdog.stop()
        super().pause()

    def stop(self):
        self.watchdog.stop()
        super().stop()

    def note_activity(self):
        self.had_activity = True
        self.last_activity = time.monotonic()

    def video_frame(self, frame):
        if frame.isValid():
            self.note_activity()

    def status_changed(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.watchdog.stop()

    def backend_error(self, error, *_):
        if error != QMediaPlayer.Error.NoError:
            self.fail_stream()

    def check_progress(self):
        timeout = self.STALL_TIMEOUT if self.had_activity else self.LOAD_TIMEOUT
        if time.monotonic() - self.last_activity >= timeout:
            self.fail_stream()

    def fail_stream(self):
        if self.failed or self.source().isEmpty():
            return
        self.failed = True
        self.failed_generation = self.generation
        self.watchdog.stop()
        # Backend teardown must not re-enter the error signal's call stack.
        self.failure_timer.start(0)
        self.stream_failed.emit()

    def release_failure(self):
        if self.failed_generation != self.generation or not self.failed:
            return
        super().stop()
        super().setSource(QUrl())
        self.failure_released.emit()
