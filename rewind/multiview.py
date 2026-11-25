"""Two/four live-video tiles with exclusive audio and explicit stream cleanup."""

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QIcon
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget
from .artwork import thumbnail
from .video import VideoWidget
from .playback import StreamPlayer


class VideoTile(QFrame):
    selected = Signal(int)
    listen = Signal(int)
    stopped = Signal(int)
    status = Signal(str)

    def __init__(self, index, parent=None, artwork=None):
        super().__init__(parent)
        self.artwork = artwork
        if artwork:
            artwork.ready.connect(self.artwork_ready)
        self.index, self.channel, self.frames = index, None, 0
        self.setObjectName("videoTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        self.choose = QPushButton(f"Slot {index + 1} · Select this slot")
        self.choose.clicked.connect(lambda: self.selected.emit(index))
        self.choose.setIconSize(QSize(28, 28))
        layout.addWidget(self.choose)
        self.video = VideoWidget()
        self.video.setMinimumSize(120, 100)
        layout.addWidget(self.video, 1)
        buttons = QHBoxLayout()
        self.listen_button = QPushButton("Listen")
        self.listen_button.clicked.connect(lambda: self.listen.emit(index))
        buttons.addWidget(self.listen_button)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(lambda: self.stopped.emit(index))
        buttons.addWidget(self.stop_button)
        self.fullscreen_button = QPushButton("Full screen")
        self.fullscreen_button.clicked.connect(self.video.toggle_fullscreen)
        buttons.addWidget(self.fullscreen_button)
        layout.addLayout(buttons)
        self.player, self.audio = StreamPlayer(self), QAudioOutput(self)
        self.audio.setMuted(True)
        self.audio.setVolume(.65)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.video.pause_requested.connect(lambda: self.player.pause() if self.player.isPlaying() else self.player.play())
        self.video.volume_requested.connect(lambda change: self.audio.setVolume(max(0, min(1, self.audio.volume() + change / 100))))
        self.video.videoSink().videoFrameChanged.connect(self.frame_received)
        self.player.stream_failed.connect(self.failed)
        self.player.failure_released.connect(lambda: self.stopped.emit(self.index))
        self.stop()

    def frame_received(self, frame):
        if frame.isValid():
            self.frames += 1

    def failed(self, *_):
        if self.channel is not None:
            self.status.emit(f"Slot {self.index + 1} could not play. Check the provider's connection allowance or try another channel.")

    def play(self, channel):
        self.stop()
        self.channel = channel
        self.choose.setText(f"Slot {self.index + 1} · {channel.name}")
        if self.artwork and channel.logo_url:
            if pixmap := self.artwork.request(channel.logo_url, priority=True):
                self.choose.setIcon(thumbnail(pixmap, QSize(28, 28)))
        self.listen_button.setEnabled(True)
        self.stop_button.setEnabled(True)
        self.fullscreen_button.setEnabled(True)
        self.player.setSource(QUrl(channel.url))
        self.player.play()

    def stop(self):
        self.video.leave_fullscreen()
        self.player.stop()
        self.player.setSource(QUrl())
        self.audio.setMuted(True)
        self.listen_button.setText("Listen")
        self.channel = None
        self.choose.setText(f"Slot {self.index + 1} · Empty")
        self.choose.setIcon(QIcon())
        self.listen_button.setEnabled(False)
        self.stop_button.setEnabled(False)
        self.fullscreen_button.setEnabled(False)

    def mark_selected(self, selected):
        self.setStyleSheet("QFrame#videoTile { border: 2px solid " + ("#a9eb8d" if selected else "#344250") + "; border-radius: 8px; }")

    def artwork_ready(self, url, pixmap):
        if self.channel and self.channel.logo_url == url:
            self.choose.setIcon(thumbnail(pixmap, QSize(28, 28)))


class MultiviewWidget(QWidget):
    status = Signal(str)

    def __init__(self, parent=None, artwork=None):
        super().__init__(parent)
        self.selected_slot = 0
        self.limit = None
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.layout_choice = QComboBox()
        self.layout_choice.addItem("2 channels", 2)
        self.layout_choice.addItem("4 channels", 4)
        self.layout_choice.currentIndexChanged.connect(self.change_layout)
        controls.addWidget(self.layout_choice)
        self.add_button = QPushButton("Add selected channel to slot 1")
        self.add_button.setObjectName("primary")
        controls.addWidget(self.add_button, 1)
        self.stop_all_button = QPushButton("Stop all")
        self.stop_all_button.clicked.connect(self.stop_all)
        controls.addWidget(self.stop_all_button)
        layout.addLayout(controls)
        self.allowance = QLabel("Each playing tile uses one provider stream connection. Only the Listen tile has audio.")
        self.allowance.setWordWrap(True)
        layout.addWidget(self.allowance)
        volume = QHBoxLayout()
        volume.addWidget(QLabel("Volume"))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(65)
        self.volume.valueChanged.connect(self.set_volume)
        volume.addWidget(self.volume, 1)
        layout.addLayout(volume)
        self.grid = QGridLayout()
        self.tiles = [VideoTile(index, self, artwork) for index in range(4)]
        for tile in self.tiles:
            tile.selected.connect(self.select_slot)
            tile.listen.connect(self.listen_to)
            tile.stopped.connect(self.stop_tile)
            tile.status.connect(self.status.emit)
        layout.addLayout(self.grid, 1)
        self.change_layout()

    def change_layout(self, *_):
        count = self.layout_choice.currentData() or 2
        for tile in self.tiles:
            self.grid.removeWidget(tile)
            if tile.index >= count:
                tile.stop()
            tile.setVisible(tile.index < count)
            if tile.index < count:
                self.grid.addWidget(tile, 0 if count == 2 else tile.index // 2, tile.index % 2)
        self.select_slot(min(self.selected_slot, count - 1))
        if not any(tile.channel and not tile.audio.isMuted() for tile in self.tiles):
            self.listen_to(next((tile.index for tile in self.tiles if tile.channel), 0))

    def set_allowance(self, maximum):
        self.limit = maximum if maximum and maximum > 0 else None
        self.allowance.setText((f"Provider allowance: {self.limit} simultaneous stream(s). " if self.limit else
                                "Provider allowance not specified. ") +
                               "Each playing tile uses one connection; audio plays from the Listen tile.")

    def select_slot(self, index):
        self.selected_slot = index
        for tile in self.tiles:
            tile.mark_selected(tile.index == index)
        self.add_button.setText(f"Add selected channel to slot {index + 1}")

    def add_channel(self, channel):
        tile = self.tiles[self.selected_slot]
        active = sum(item.channel is not None for item in self.tiles)
        if tile.channel is None and self.limit is not None and active >= self.limit:
            self.status.emit(f"Your provider reports a limit of {self.limit} simultaneous stream(s). Stop or replace a tile first.")
            return False
        audible = any(item.channel and not item.audio.isMuted() for item in self.tiles)
        was_audible = tile.channel is not None and not tile.audio.isMuted()
        tile.play(channel)
        if not audible or was_audible:
            self.listen_to(tile.index)
        self.status.emit(f"Playing {channel.name} in slot {tile.index + 1}")
        return True

    def listen_to(self, index):
        for tile in self.tiles:
            active = tile.index == index and tile.channel is not None
            tile.audio.setMuted(not active)
            tile.listen_button.setText("Listening" if active else "Listen")

    def stop_tile(self, index):
        self.tiles[index].stop()
        if not any(tile.channel and not tile.audio.isMuted() for tile in self.tiles):
            self.listen_to(next((tile.index for tile in self.tiles if tile.channel), 0))

    def stop_all(self):
        for tile in self.tiles:
            tile.stop()

    def set_volume(self, value):
        for tile in self.tiles:
            tile.audio.setVolume(value / 100)
