from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QRunnable, QSettings, QSignalBlocker, QSize, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
    QMessageBox, QProgressBar, QPushButton, QSizePolicy, QSlider, QSpinBox, QSplitter, QTabWidget,
    QGridLayout, QStackedWidget, QVBoxLayout, QWidget,
)

from . import __version__, catalog, provider
from .catalog import Episode, Title
from .core import UTC, Channel, Programme, Source, catchup_seek_step, catchup_url, http_url, replayable
from .demo import create_demo
from .guide import GuideStore
from .settings import save_source
from .library_ui import LibraryWidget
from .multiview import MultiviewWidget
from .artwork import ArtworkCache, placeholder, thumbnail, visible_rows
from .video import TimelineSlider, VideoWidget
from .playback import StreamPlayer
from .watch_history import PlaybackSession, WatchHistory, WatchItem, format_position
from .watch_history_ui import WatchHistoryWidget


STYLE = """
QWidget { background: #11161c; color: #e8edf2; font-family: 'DejaVu Sans'; font-size: 13px; }
QMainWindow { background: #11161c; }
QFrame#sidebar { background: #171e26; }
QFrame#sidebar QLabel { background: transparent; }
QLabel#brand { font-size: 23px; font-weight: 700; letter-spacing: -1px; color: #f4f7fa; }
QLabel#accent { color: #a9eb8d; font-weight: 700; }
QLabel#muted { color: #8e9caa; font-size: 12px; }
QLabel#heading { font-size: 21px; font-weight: 700; }
QLabel#eyebrow { color: #9dacbb; font-size: 11px; font-weight: 700; letter-spacing: 2px; }
QLabel#status { color: #a7b6c5; padding: 8px 0; font-size: 12px; }
QLineEdit, QComboBox, QSpinBox { background: #202a35; border: 1px solid #344250; border-radius: 7px; padding: 9px; }
QLineEdit:focus, QComboBox:focus { border-color: #a9eb8d; }
QPushButton { background: #232e3a; border: 1px solid #354351; border-radius: 7px; padding: 9px 14px; font-weight: 600; }
QPushButton:hover { background: #314151; border-color: #6b7f90; }
QPushButton:checked { background: #a9eb8d; color: #13220e; border-color: #a9eb8d; }
QPushButton:disabled { color: #637382; background: #1a232d; border-color: #283440; }
QPushButton#primary { background: #a9eb8d; color: #13220e; border: none; }
QPushButton#primary:hover { background: #c0f4aa; }
QPushButton#primary:disabled { background: #384637; color: #8b9b87; }
QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { padding: 9px 10px; margin: 2px 0; border-radius: 7px; }
QListWidget::item:hover { background: #24313e; }
QListWidget::item:selected { background: #2c3d35; color: #c6f5b3; }
QScrollBar:vertical { background: #171e26; width: 8px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #40505f; min-height: 30px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QSlider::groove:horizontal { background: #33404d; height: 4px; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #a9eb8d; border-radius: 2px; }
QSlider::handle:horizontal { background: #d5f6c8; width: 12px; margin: -4px 0; border-radius: 6px; }
QTabWidget::pane { border: 1px solid #354351; border-radius: 6px; }
QTabBar::tab { background: #202a35; padding: 12px 24px; }
QTabBar::tab:selected { color: #a9eb8d; background: #2c3946; }
QSplitter::handle { background: #293541; height: 3px; }
QSplitter#windowLayout::handle, QSplitter#playerLayout::handle { background: #354351; }
QSplitter#windowLayout::handle:hover, QSplitter#playerLayout::handle:hover { background: #8fbf75; }
QMenu::item { padding: 8px 24px 8px 26px; }
QMenu::item:selected { background: #314151; }
QListWidget#posterGallery::item { background: #171e26; padding: 6px 4px; margin: 3px; margin-right: 8px; }
QListWidget#posterGallery::item:hover { background: #24313e; }
QListWidget#posterGallery::item:selected { background: #2c3d35; }
"""


def label(text, name=""):
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


@dataclass(frozen=True)
class CatchupPlayback:
    channel: Channel
    programme: Programme
    source: Source

    @property
    def seek_step(self):
        return catchup_seek_step(self.channel)

    @property
    def duration_ms(self):
        return int((self.programme.end - self.programme.start).total_seconds() * 1000)

    def start_at(self, position_ms):
        position_ms = max(0, min(position_ms, self.duration_ms - 1))
        start = self.programme.start + timedelta(milliseconds=position_ms)
        step = self.seek_step
        if step:
            timestamp = int(start.timestamp())
            start = datetime.fromtimestamp(timestamp - timestamp % step, UTC)
        return start


class WorkerSignals(QObject):
    success = Signal(object)
    failure = Signal(str)


class Worker(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = WorkerSignals()

    def run(self):
        try:
            self.signals.success.emit(self.function())
        except provider.ProviderError as error:
            self.signals.failure.emit(str(error))
        except ValueError as error:
            # Only our validation messages are suitable for the interface.
            # JSON/URL/parser exception messages can contain provider secrets.
            message = str(error) if type(error) is ValueError and "http" not in str(error).lower() else "The provider returned an invalid response. Check the source details."
            self.signals.failure.emit(message)
        except Exception:
            self.signals.failure.emit("Could not load the provider. Check the address, connection and account details.")


class ConnectDialog(QDialog):
    def __init__(self, parent, source=None, remember=True):
        super().__init__(parent)
        self.setWindowTitle("Connect your television")
        self.setMinimumWidth(530)
        layout = QVBoxLayout(self)
        layout.addWidget(label("Add your IPTV source", "heading"))
        hint = label("Use your provider's Xtream account or M3U playlist.", "muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.tabs = QTabWidget()
        self.server, self.username, self.password = QLineEdit(), QLineEdit(), QLineEdit()
        self.server.setPlaceholderText("https://provider.example:8080")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        account = QWidget()
        form = QFormLayout(account)
        form.addRow("Server address", self.server)
        form.addRow("Username", self.username)
        form.addRow("Password", self.password)
        self.tabs.addTab(account, "Xtream Codes")
        playlist = QWidget()
        form = QFormLayout(playlist)
        self.playlist = QLineEdit()
        self.playlist.setPlaceholderText("https://provider.example/playlist.m3u")
        form.addRow("Playlist address", self.playlist)
        self.tabs.addTab(playlist, "M3U playlist")
        layout.addWidget(self.tabs)
        form = QFormLayout()
        self.epg = QLineEdit()
        self.epg.setPlaceholderText("Optional — discovered automatically where available")
        self.days = QSpinBox()
        self.days.setRange(3, 14)
        self.days.setValue(3)
        self.days.setSuffix(" days")
        form.addRow("XMLTV guide address", self.epg)
        form.addRow("Archive depth if unspecified", self.days)
        layout.addLayout(form)
        self.remember = QCheckBox("Remember my login and connect automatically next time")
        self.remember.setChecked(remember)
        layout.addWidget(self.remember)
        explanation = label("Catch-up needs a provider archive. Explicit channel limits are respected.\nSaved source details include your account credentials.", "muted")
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Connect")
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        if source and source.kind in {"xtream", "m3u"}:
            self.tabs.setCurrentIndex(0 if source.kind == "xtream" else 1)
            (self.server if source.kind == "xtream" else self.playlist).setText(source.address)
            self.username.setText(source.username)
            self.password.setText(source.password)
            self.epg.setText(source.epg)
            self.days.setValue(source.default_days)

    def validate(self):
        try:
            address = self.server.text() if self.tabs.currentIndex() == 0 else self.playlist.text()
            http_url(address)
            if self.epg.text().strip():
                http_url(self.epg.text())
            if self.tabs.currentIndex() == 0 and (not self.username.text().strip() or not self.password.text()):
                raise ValueError("Enter your provider username and password.")
        except ValueError as error:
            QMessageBox.information(self, "Check source", str(error))
            return
        self.accept()

    def source(self):
        address = (self.server.text().strip().rstrip("/") if self.tabs.currentIndex() == 0
                   else self.playlist.text().strip())
        return Source("xtream" if self.tabs.currentIndex() == 0 else "m3u",
                      address,
                      self.username.text().strip(), self.password.text(), self.epg.text().strip(), self.days.value())


class MainWindow(QMainWindow):
    DEFAULT_SIDEBAR_WIDTH = 275
    DEFAULT_GUIDE_PERCENT = 46

    def __init__(self, directory: Path):
        super().__init__()
        self.directory = directory
        self.store = GuideStore(directory / "guide.sqlite3")
        self.watch_history = WatchHistory(directory / "watch-history.sqlite3")
        self.watch_session = None
        self.history_request = 0
        self.layout_settings = QSettings(str(directory / "layout.ini"), QSettings.Format.IniFormat)
        self.source: Source | None = None
        self.connection_draft: Source | None = None
        self.remember_login = True
        self.channels: list[Channel] = []
        self.selected_channel: Channel | None = None
        self.selected_date = datetime.now().date()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.jobs: set[Worker] = set()
        self.is_archive = False
        self.catchup = None
        self.catchup_offset_ms = 0
        self.decoded_frames = 0
        self.last_error = ""
        self.last_play_request = None
        self.last_connection_error = ""
        self.connection_notice = None
        self.closing = False
        self.active_section = "live"
        self.video_expanded = False
        self.playback_type = "live"
        self.source_epoch = 0
        self.library_cache, self.detail_cache = {}, {}
        self.library_requests = set()
        self.detail_requests = set()
        self.artwork = ArtworkCache(directory / "artwork", self)
        self.artwork.ready.connect(self.channel_artwork_ready)
        self.channel_placeholder = thumbnail(placeholder(QSize(40, 40), "TV"), QSize(40, 40))
        self.setWindowTitle(f"Rewind IPTV {__version__}")
        self.setMinimumSize(900, 600)
        self.setStyleSheet(STYLE)
        self._build_ui()
        available = self.screen().availableGeometry()
        self.resize(min(1240, available.width()), min(880, max(600, available.height() - 60)))
        self.restore_panel_sizes()
        self.player = StreamPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.65)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.resume_timer = QTimer(self)
        self.resume_timer.setSingleShot(True)
        self.resume_timer.timeout.connect(self.apply_resume_position)
        self.player.positionChanged.connect(self.position_changed)
        self.player.durationChanged.connect(self.duration_changed)
        self.player.seekableChanged.connect(self.refresh_timeline)
        self.player.mediaStatusChanged.connect(self.media_status_changed)
        self.player.playbackStateChanged.connect(self.playback_changed)
        self.player.stream_failed.connect(self.media_error)
        self.video.videoSink().videoFrameChanged.connect(self.frame_decoded)
        self.volume.valueChanged.connect(lambda value: self.audio.setVolume(value / 100))
        QShortcut(QKeySequence("Space"), self, activated=lambda: self.playback_shortcut(self.toggle_pause))
        QShortcut(QKeySequence("F"), self, activated=lambda: self.playback_shortcut(self.toggle_fullscreen))
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_fullscreen)
        QShortcut(QKeySequence("Escape"), self, activated=self.exit_video_view)
        self.video.pause_requested.connect(self.toggle_pause)
        self.video.volume_requested.connect(lambda change: self.volume.setValue(self.volume.value() + change))

    def _build_ui(self):
        self.window_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.window_splitter.setObjectName("windowLayout")
        self.window_splitter.setChildrenCollapsible(False)
        self.window_splitter.setHandleWidth(7)
        self.setCentralWidget(self.window_splitter)
        sidebar = QFrame()
        self.sidebar = sidebar
        sidebar.setObjectName("sidebar")
        sidebar.setMinimumWidth(225)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(20, 26, 20, 20)
        side.setSpacing(15)
        side.addWidget(label("↶  rewind", "brand"))
        side.addWidget(label("TELEVISION, ON YOUR TIME", "eyebrow"))
        navigation = QGridLayout()
        self.navigation = {}
        for index, (key, name) in enumerate((("live", "Live TV"), ("movies", "Movies"), ("series", "Series"), ("multiview", "Multiview"))):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setChecked(key == "live")
            button.clicked.connect(lambda checked=False, section=key: self.switch_section(section))
            navigation.addWidget(button, index // 2, index % 2)
            self.navigation[key] = button
        history_button = QPushButton("Watch history")
        history_button.setCheckable(True)
        history_button.clicked.connect(lambda: self.switch_section("history"))
        navigation.addWidget(history_button, 2, 0, 1, 2)
        self.navigation["history"] = history_button
        side.addLayout(navigation)
        self.connect_button = QPushButton("＋  Connect source")
        self.connect_button.setObjectName("primary")
        self.connect_button.clicked.connect(self.connect_source)
        side.addWidget(self.connect_button)
        self.connection_progress = QProgressBar()
        self.connection_progress.setRange(0, 0)
        self.connection_progress.setTextVisible(False)
        self.connection_progress.setFixedHeight(6)
        self.connection_progress.hide()
        side.addWidget(self.connection_progress)
        self.connection_label = label("", "muted")
        self.connection_label.setWordWrap(True)
        self.connection_label.hide()
        side.addWidget(self.connection_label)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search channels…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_channels)
        side.addWidget(self.search)
        self.groups = QComboBox()
        self.groups.addItem("All channels")
        self.groups.currentTextChanged.connect(self.filter_channels)
        side.addWidget(self.groups)
        count_row = QHBoxLayout()
        count_row.addWidget(label("YOUR CHANNELS", "eyebrow"))
        self.channel_count = label("0", "muted")
        count_row.addWidget(self.channel_count, alignment=Qt.AlignmentFlag.AlignRight)
        self.channel_header = QWidget()
        self.channel_header.setStyleSheet("background: transparent;")
        self.channel_header.setLayout(count_row)
        side.addWidget(self.channel_header)
        self.channel_list = QListWidget()
        self.channel_list.setIconSize(QSize(40, 40))
        self.channel_list.setObjectName("channels")
        self.channel_list.currentItemChanged.connect(self.select_channel)
        self.channel_list.itemDoubleClicked.connect(lambda _: self.add_multiview_channel() if self.active_section == "multiview" else self.play_live())
        self.channel_image_timer = QTimer(self)
        self.channel_image_timer.setSingleShot(True)
        self.channel_image_timer.setInterval(30)
        self.channel_image_timer.timeout.connect(self.load_channel_artwork)
        self.channel_list.verticalScrollBar().valueChanged.connect(lambda *_: self.channel_image_timer.start())
        side.addWidget(self.channel_list, 1)
        self.catchup_hint = label("↶  Catch-up available", "accent")
        side.addWidget(self.catchup_hint)
        self.live_sidebar_widgets = [self.search, self.groups, self.channel_header, self.channel_list, self.catchup_hint]
        self.sidebar_space = QWidget()
        self.sidebar_space.setStyleSheet("background: transparent;")
        side.addWidget(self.sidebar_space, 1)
        self.sidebar_space.hide()
        self.demo_button = QPushButton("Try the local demo")
        self.demo_button.clicked.connect(self.load_demo)
        side.addWidget(self.demo_button)
        self.forget = QPushButton("Forget saved source")
        self.forget.clicked.connect(self.forget_source)
        self.forget.setVisible((self.directory / "source.json").exists())
        self.save_login_button = QPushButton("Save login")
        self.save_login_button.setToolTip("Remember this account on this device and reconnect next time.")
        self.save_login_button.setEnabled(False)
        self.save_login_button.clicked.connect(self.save_login)
        side.addWidget(self.save_login_button)
        side.addWidget(self.forget)
        self.window_splitter.addWidget(sidebar)

        main_panel = QWidget()
        main = QVBoxLayout(main_panel)
        main.setContentsMargins(26, 23, 26, 16)
        main.setSpacing(12)
        self.window_splitter.addWidget(main_panel)
        self.window_splitter.setStretchFactor(0, 0)
        self.window_splitter.setStretchFactor(1, 1)
        top = QHBoxLayout()
        title = QVBoxLayout()
        title.addWidget(label("THE WATCH ROOM", "eyebrow"))
        self.heading = label("Make time for good television.", "heading")
        self.heading.setWordWrap(True)
        self.heading.setMaximumHeight(70)
        title.addWidget(self.heading)
        top.addLayout(title, 1)
        self.mode_badge = label("3 DAYS OF CATCH-UP", "accent")
        top.addWidget(self.mode_badge)
        layout_button = QPushButton("Layout")
        top.addWidget(layout_button)
        main.addLayout(top)
        self.return_button = QPushButton("← Back to library")
        self.return_button.clicked.connect(lambda: self.switch_section(self.active_section))
        self.return_button.hide()
        main.addWidget(self.return_button)
        panels = QSplitter(Qt.Orientation.Vertical)
        panels.setObjectName("playerLayout")
        panels.setChildrenCollapsible(False)
        panels.setHandleWidth(7)
        video_panel = QWidget()
        self.video_layout = video_layout = QVBoxLayout(video_panel)
        video_layout.setContentsMargins(0, 0, 0, 0)
        video_layout.setSpacing(8)
        self.video = VideoWidget()
        self.video.setMinimumHeight(180)
        self.video.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.video.setStyleSheet("background: #090d11;")
        video_layout.addWidget(self.video, 1)
        self.controls_bar = QWidget()
        controls = QHBoxLayout(self.controls_bar)
        controls.setContentsMargins(0, 0, 0, 0)
        self.pause = QPushButton("Play")
        self.pause.clicked.connect(self.toggle_pause)
        controls.addWidget(self.pause)
        self.seek = TimelineSlider()
        self.seek.setEnabled(False)
        self.seek.sliderMoved.connect(self.show_seek_time)
        self.seek.valueChanged.connect(self.seek_to)
        controls.addWidget(self.seek, 1)
        self.time_label = label("LIVE", "muted")
        controls.addWidget(self.time_label)
        controls.addWidget(label("Volume", "muted"))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(65)
        self.volume.setFixedWidth(85)
        controls.addWidget(self.volume)
        self.expand_video_button = QPushButton("Expand video")
        self.expand_video_button.setToolTip("Give the video more space inside the app window")
        self.expand_video_button.clicked.connect(lambda: self.set_video_expanded(not self.video_expanded))
        controls.addWidget(self.expand_video_button)
        fullscreen = QPushButton("Full screen")
        fullscreen.setObjectName("fullscreen")
        fullscreen.setToolTip("Video full screen (F or F11); Escape to leave. You can also double-click the video.")
        fullscreen.clicked.connect(self.toggle_fullscreen)
        controls.addWidget(fullscreen)
        self.video.fullScreenChanged.connect(lambda active: fullscreen.setText("Exit full screen" if active else "Full screen"))
        video_layout.addWidget(self.controls_bar)
        self.now_playing = label("Connect a source or try the demo to start watching.", "muted")
        video_layout.addWidget(self.now_playing)
        panels.addWidget(video_panel)

        guide_panel = QWidget()
        self.guide_panel = guide_panel
        guide_layout = QVBoxLayout(guide_panel)
        guide_layout.setContentsMargins(0, 12, 0, 0)
        guide_layout.setSpacing(10)
        guide_top = QHBoxLayout()
        guide_top.addWidget(label("Programme guide", "heading"), 1)
        self.refresh_button = QPushButton("↻  Refresh guide")
        self.refresh_button.clicked.connect(self.refresh_guide)
        guide_top.addWidget(self.refresh_button)
        self.live_button = QPushButton("●  Watch live")
        self.live_button.clicked.connect(self.play_live)
        self.live_button.setEnabled(False)
        guide_top.addWidget(self.live_button)
        guide_layout.addLayout(guide_top)
        dates = QHBoxLayout()
        self.day_buttons = []
        for offset in (-3, -2, -1, 0):
            day = datetime.now().date() + timedelta(days=offset)
            text = "Today" if offset == 0 else ("Yesterday" if offset == -1 else day.strftime("%a %d %b"))
            button = QPushButton(text)
            button.setObjectName(f"day-{abs(offset)}")
            button.setCheckable(True)
            button.setChecked(offset == 0)
            button.clicked.connect(lambda checked=False, value=day: self.set_day(value))
            dates.addWidget(button)
            self.day_buttons.append((day, button))
        self.history_button = QPushButton("Fetch channel history")
        self.history_button.setToolTip("Ask an Xtream provider for this channel's archived schedule")
        self.history_button.clicked.connect(self.fetch_channel_history)
        self.history_button.setEnabled(False)
        dates.addWidget(self.history_button)
        guide_layout.addLayout(dates)
        self.guide_hint = label("Choose a channel to see its schedule.", "muted")
        self.guide_hint.setWordWrap(True)
        guide_layout.addWidget(self.guide_hint)
        self.programmes = QListWidget()
        self.programmes.setObjectName("programmes")
        self.programmes.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.programmes.currentItemChanged.connect(self.select_programme)
        self.programmes.itemDoubleClicked.connect(lambda _: self.watch_programme())
        guide_layout.addWidget(self.programmes, 1)
        details = QHBoxLayout()
        self.description = label("", "muted")
        self.description.setWordWrap(True)
        self.description.setMaximumHeight(42)
        details.addWidget(self.description, 1)
        self.watch = QPushButton("Watch programme")
        self.watch.setObjectName("primary")
        self.watch.setEnabled(False)
        self.watch.clicked.connect(self.watch_programme)
        details.addWidget(self.watch)
        guide_layout.addLayout(details)
        panels.addWidget(guide_panel)
        self.live_page = panels
        self.pages = QStackedWidget()
        self.pages.addWidget(panels)
        self.library = LibraryWidget(artwork=self.artwork, watch_entry=self.find_watch_entry)
        self.library.play_requested.connect(self.play_library_item)
        self.library.title_selected.connect(self.load_title_details)
        self.library.reload_requested.connect(lambda: self.load_library(force=True))
        self.pages.addWidget(self.library)
        self.history_view = WatchHistoryWidget()
        self.history_view.play_requested.connect(self.play_history_entry)
        self.pages.addWidget(self.history_view)
        self.multiview = MultiviewWidget(artwork=self.artwork)
        self.multiview.add_button.clicked.connect(self.add_multiview_channel)
        self.multiview.status.connect(self.set_status)
        self.pages.addWidget(self.multiview)
        main.addWidget(self.pages, 1)
        self.status = label("Ready · Source details stay on this device.", "status")
        self.status.setWordWrap(True)
        main.addWidget(self.status)
        layout_button.setMenu(self.create_layout_menu(layout_button))
        self.window_splitter.splitterMoved.connect(self.remember_sidebar_width)
        self.live_page.splitterMoved.connect(self.remember_guide_size)

    def create_layout_menu(self, parent):
        menu = QMenu(parent)
        self.layout_options = []
        options = (
            ("Sidebar on right", "sidebar_on_right", self.move_sidebar),
            ("Playback controls above video", "controls_above", self.move_playback_controls),
            ("Programme guide above video", "guide_above", self.move_guide),
        )
        for title, key, move in options:
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(self.layout_settings.value(key, False, type=bool))
            move(action.isChecked())
            action.toggled.connect(move)
            action.toggled.connect(lambda checked, name=key: self.layout_settings.setValue(name, checked))
            self.layout_options.append(action)
        menu.addSeparator()
        menu.addAction("Reset layout", self.reset_layout)
        return menu

    @staticmethod
    def move_splitter_panel(splitter, panel, index):
        previous_index = splitter.indexOf(panel)
        if previous_index != index:
            sizes = splitter.sizes()
            splitter.insertWidget(index, panel)
            if all(sizes):
                splitter.setSizes(sizes[::-1])

    def move_sidebar(self, right):
        self.move_splitter_panel(self.window_splitter, self.sidebar, int(right))
        self.window_splitter.handle(1).setToolTip("Drag to resize the sidebar")

    def move_playback_controls(self, above):
        self.video_layout.removeWidget(self.controls_bar)
        self.video_layout.insertWidget(0 if above else 1, self.controls_bar)

    def move_guide(self, above):
        self.move_splitter_panel(self.live_page, self.guide_panel, 0 if above else 1)
        self.live_page.handle(1).setToolTip("Drag to resize the programme guide")

    def remember_sidebar_width(self):
        if self.sidebar.isVisible():
            self.layout_settings.setValue("sidebar_width", self.sidebar.width())
            self.channel_image_timer.start()

    def remember_guide_size(self):
        sizes = self.live_page.sizes()
        if all(sizes):
            guide = sizes[self.live_page.indexOf(self.guide_panel)]
            self.layout_settings.setValue("guide_percent", round(100 * guide / sum(sizes)))

    def restore_panel_sizes(self):
        width = self.layout_settings.value("sidebar_width", self.DEFAULT_SIDEBAR_WIDTH, type=int)
        width = min(max(width, self.sidebar.minimumWidth()), self.width() // 2)
        widths = [width, self.width() - width]
        self.window_splitter.setSizes(widths if self.window_splitter.indexOf(self.sidebar) == 0 else widths[::-1])
        percent = self.layout_settings.value("guide_percent", self.DEFAULT_GUIDE_PERCENT, type=int)
        guide = min(90, max(10, percent)) * 10
        heights = [1000 - guide, guide]
        self.live_page.setSizes(heights if self.live_page.indexOf(self.guide_panel) == 1 else heights[::-1])

    def reset_layout(self):
        self.set_video_expanded(False)
        for action in self.layout_options:
            action.setChecked(False)
        self.layout_settings.remove("sidebar_width")
        self.layout_settings.remove("guide_percent")
        self.restore_panel_sizes()

    def work(self, function, callback, failure=None):
        worker = Worker(function)
        self.jobs.add(worker)
        def done(value):
            self.jobs.discard(worker)
            if not self.closing:
                callback(value)
        def failed(message):
            self.jobs.discard(worker)
            if not self.closing:
                (failure or self.set_status)(message)
        worker.signals.success.connect(done)
        worker.signals.failure.connect(failed)
        self.pool.start(worker)

    def set_status(self, text):
        self.status.setText(text)

    def connect_source(self):
        source = self.connection_draft or self.source
        if source is None:
            try:
                source = Source(**json.loads((self.directory / "source.json").read_text()))
            except (OSError, ValueError, TypeError):
                pass
        dialog = ConnectDialog(self, source, self.remember_login)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_source(dialog.source(), dialog.remember.isChecked())

    def load_source(self, source: Source, remember=False):
        self.connection_draft = source
        self.remember_login = remember
        self.video.leave_fullscreen()
        self.multiview.stop_all()
        self.stop_playback()
        self.last_connection_error = ""
        self.connect_button.setEnabled(False)
        self.connect_button.setText("Connecting…")
        self.demo_button.setEnabled(False)
        self.connection_progress.show()
        self.connection_label.setText("Downloading your channel list…")
        self.connection_label.show()
        self.set_status("Connecting to your provider…")
        def finished():
            self.connect_button.setEnabled(True)
            self.connect_button.setText("＋  Connect source")
            self.demo_button.setEnabled(True)
            self.connection_progress.hide()
        def loaded(result):
            channels, connected = result
            self.connection_label.setText(f"Loading {len(channels):,} channels…")
            self.install_source(connected, channels)
            finished()
            self.connection_label.setText(f"Connected · {len(channels):,} channels")
            if remember:
                if not self.save_login():
                    self.connection_label.setText("Connected · Could not save account details on this device.")
            else:
                self.forget_source(announce=False)
            self.refresh_guide()
        def failed(message):
            finished()
            self.last_connection_error = message
            self.connection_label.setText("Connection failed — click Connect source to try again.")
            self.set_status(message)
            self.connection_notice = QMessageBox(self)
            self.connection_notice.setWindowTitle("Could not load channels")
            self.connection_notice.setIcon(QMessageBox.Icon.Warning)
            self.connection_notice.setTextFormat(Qt.TextFormat.PlainText)
            self.connection_notice.setText(message)
            self.connection_notice.setInformativeText("Your previous channel list has been kept. Check the source details, then try connecting again.")
            self.connection_notice.open()
        self.work(lambda: provider.load_channels(source), loaded, failed)

    def restore_source(self):
        path = self.directory / "source.json"
        if path.exists():
            try:
                self.load_source(Source(**json.loads(path.read_text())), remember=True)
            except (OSError, ValueError, TypeError):
                self.set_status("The saved source could not be read. Connect it again.")

    def forget_source(self, checked=False, announce=True):
        try:
            (self.directory / "source.json").unlink(missing_ok=True)
        except OSError:
            self.set_status("Could not remove the saved login. Check this device's folder permissions.")
            return
        self.forget.hide()
        self.remember_login = False
        self.save_login_button.setText("Save login")
        self.save_login_button.setEnabled(bool(self.source and self.source.kind != "demo"))
        if announce:
            self.set_status("Saved login removed. This session stays connected.")

    def save_login(self):
        if self.source is None or self.source.kind == "demo":
            return False
        try:
            save_source(self.directory / "source.json", self.source)
        except OSError:
            self.set_status("Connected, but the login could not be saved. Check this device's folder permissions and try Save login again.")
            return False
        self.remember_login = True
        self.save_login_button.setText("Login saved")
        self.save_login_button.setEnabled(False)
        self.forget.show()
        self.set_status("Login saved on this device. Rewind will connect automatically next time.")
        return True

    def load_demo(self):
        self.demo_button.setEnabled(False)
        self.set_status("Preparing the local demo video…")
        def loaded(result):
            source, channels, programmes = result
            self.store.merge(source.key, programmes)
            self.install_source(source, channels)
            self.demo_button.setEnabled(True)
            self.set_status("DEMO · Local test video and sample schedules. Connect your provider for real television.")
            self.play_live()
        def failed(message):
            self.demo_button.setEnabled(True)
            self.set_status(message)
        self.work(lambda: create_demo(self.directory), loaded, failed)

    def install_source(self, source, channels):
        self.video.leave_fullscreen()
        self.stop_playback()
        self.multiview.stop_all()
        self.source_epoch += 1
        self.library_cache.clear()
        self.detail_cache.clear()
        self.source, self.channels = source, channels
        self.save_login_button.setText("Save login")
        self.save_login_button.setEnabled(source.kind != "demo")
        self.artwork.configure_source(source)
        self.search.clear()
        self.groups.blockSignals(True)
        self.groups.clear()
        self.groups.addItems(["All channels"] + sorted({channel.group for channel in channels}))
        self.groups.blockSignals(False)
        self.filter_channels()
        self.switch_section("live")

    def filter_channels(self):
        previous = self.selected_channel.key if self.selected_channel else None
        self.channel_list.clear()
        self.selected_channel = None
        query, group = self.search.text().casefold(), self.groups.currentText()
        selection = 0
        for channel in self.channels:
            if query not in channel.name.casefold() or group not in {"All channels", channel.group}:
                continue
            depth = (f"{channel.days}d" if channel.days else "archive") if channel.catchup else "live only"
            item = QListWidgetItem(f"{'↶' if channel.catchup else '●'}   {channel.name}\n      {depth}")
            item.setSizeHint(QSize(210, 62))
            item.setIcon(self.channel_placeholder)
            item.setData(Qt.ItemDataRole.UserRole, channel)
            self.channel_list.addItem(item)
            if channel.key == previous:
                selection = self.channel_list.count() - 1
        self.channel_count.setText(str(self.channel_list.count()))
        self.channel_list.setCurrentRow(selection)
        self.channel_image_timer.start()
        if not self.channel_list.count():
            if self.active_section == "live":
                self.heading.setText("No matching channels")
            self.live_button.setEnabled(False)
            self.render_guide()

    def select_channel(self, item, _previous=None):
        if item is None:
            return
        self.selected_channel = item.data(Qt.ItemDataRole.UserRole)
        self.history_button.setEnabled(self.source is not None and self.source.kind == "xtream")
        if self.active_section == "live":
            self.heading.setText(self.selected_channel.name)
        self.live_button.setEnabled(True)
        self.render_guide()

    def set_day(self, day):
        self.selected_date = day
        for value, button in self.day_buttons:
            button.setChecked(day == value)
        self.render_guide()

    def render_guide(self):
        self.programmes.clear()
        self.watch.setEnabled(False)
        self.description.clear()
        channel, source = self.selected_channel, self.source
        if channel is None or source is None:
            self.guide_hint.setText("Choose a channel to see its schedule.")
            return
        # astimezone() without a fixed tz argument follows local DST rules for
        # the selected date, rather than reusing today's UTC offset.
        start = datetime.combine(self.selected_date, time.min).astimezone(UTC)
        end = datetime.combine(self.selected_date + timedelta(days=1), time.min).astimezone(UTC)
        programmes = self.store.window(source.key, channel.epg_id, start, end)
        now = datetime.now(UTC)
        live_row = -1
        for programme in programmes:
            live = programme.start <= now < programme.end
            can_replay = replayable(channel, programme, now, source.default_days)
            action = "LIVE NOW" if live else ("↶ REPLAY" if can_replay else ("UPCOMING" if programme.start > now else "UNAVAILABLE"))
            item = QListWidgetItem(f"{programme.start.astimezone():%H:%M} – {programme.end.astimezone():%H:%M}    {programme.title}\n{action}")
            item.setSizeHint(QSize(500, 60))
            item.setData(Qt.ItemDataRole.UserRole, programme)
            if not live and not can_replay:
                item.setForeground(QColor("#7b8a99"))
            self.programmes.addItem(item)
            if live:
                live_row = self.programmes.count() - 1
        if programmes:
            days = channel.archive_days(source.default_days)
            self.guide_hint.setText(f"{self.selected_date:%A, %d %B} · {len(programmes)} programmes · " +
                                    (f"{days}-day provider archive" if channel.catchup else "This channel has no provider catch-up"))
            if live_row >= 0:
                self.programmes.setCurrentRow(live_row)
                self.programmes.scrollToItem(self.programmes.currentItem(), QAbstractItemView.ScrollHint.PositionAtCenter)
        else:
            self.guide_hint.setText("No listings for this day. Refresh the guide; older listings depend on your provider's feed or previously saved history.")

    def select_programme(self, item, _previous=None):
        if item is None or self.selected_channel is None or self.source is None:
            return
        programme = item.data(Qt.ItemDataRole.UserRole)
        now = datetime.now(UTC)
        live = programme.start <= now < programme.end
        self.description.setText(programme.description[:230])
        self.watch.setText("Watch live" if live else "↶  Watch replay")
        self.watch.setEnabled(live or replayable(self.selected_channel, programme, now, self.source.default_days))

    def watch_programme(self):
        item = self.programmes.currentItem()
        if item is None or self.source is None or self.selected_channel is None:
            return
        programme = item.data(Qt.ItemDataRole.UserRole)
        now = datetime.now(UTC)
        if programme.start <= now < programme.end:
            self.play_live()
            return
        self.play_catchup(CatchupPlayback(self.selected_channel, programme, self.source))

    def play_catchup(self, catchup, position_ms=0, autoplay=True):
        programme = catchup.programme
        start = catchup.start_at(position_ms)
        try:
            url = catchup_url(catchup.channel, programme, catchup.source, datetime.now(UTC),
                              start=max(start, programme.start) if position_ms else None)
        except ValueError as error:
            self.update_timeline_position(self.player.position())
            self.set_status(str(error))
            return
        offset_ms = int((start - programme.start).total_seconds() * 1000)
        self.play(url, f"↶  {programme.title} · {programme.start.astimezone():%a %d %b, %H:%M}",
                  archive=True, catchup=catchup, catchup_offset_ms=offset_ms, autoplay=autoplay)

    def play_live(self):
        if self.selected_channel:
            if self.active_section != "live":
                self.switch_section("live")
            self.play(self.selected_channel.url, f"●  {self.selected_channel.name} · Live", archive=False)

    def play(self, url, title, archive, kind=None, watch_item=None, resume_ms=0, *,
             catchup=None, catchup_offset_ms=0, autoplay=True):
        self.finish_watch_session()
        self.player.stop()
        self.last_error = ""
        self.last_play_request = (url, title, archive, kind, watch_item)
        self.is_archive = archive
        self.catchup, self.catchup_offset_ms = catchup, catchup_offset_ms
        self.playback_type = kind or ("replay" if archive else "live")
        media_url = QUrl(url)
        if catchup and catchup.seek_step and self.player.source() == media_url:
            # Two positions can share one provider timestamp. Reopen the stream
            # even when Qt would otherwise treat the URL as unchanged.
            self.player.setSource(QUrl())
        self.player.setSource(media_url)
        step = catchup.seek_step if catchup else 0
        self.seek.setSingleStep(max(5, step) * 1000)
        self.seek.setPageStep(max(60, step * 5) * 1000)
        self.seek.setToolTip("Click or drag to choose a time. Xtream catch-up starts at the selected minute."
                             if step == 60 else "Click or drag to choose a playback position.")
        self.time_label.setToolTip("Local broadcast time · elapsed time in the programme" if catchup else "")
        self.refresh_timeline()
        if watch_item and self.source:
            self.watch_session = PlaybackSession(self.source.key, watch_item, resume_ms,
                                                 duration_ms=self.player.duration())
        self.now_playing.setText(title)
        if autoplay:
            self.set_status("Opening stream…")
            self.player.play()
        else:
            self.pause.setText("Play")
            self.set_status("Position set. Press Play to resume.")

    def toggle_pause(self):
        if self.active_section == "multiview":
            tile = self.multiview.tiles[self.multiview.selected_slot]
            if tile.channel:
                tile.player.pause() if tile.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState else tile.player.play()
            return
        if self.last_error and self.last_play_request:
            watch_item = self.last_play_request[-1]
            entry = self.find_watch_entry(watch_item) if watch_item else None
            self.play(*self.last_play_request, resume_ms=entry.resume_ms if entry else 0,
                      catchup=self.catchup, catchup_offset_ms=self.catchup_offset_ms)
        elif self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        elif not self.player.source().isEmpty():
            self.player.play()
        else:
            self.play_live()

    def playback_changed(self, state):
        self.pause.setText("Pause" if state == QMediaPlayer.PlaybackState.PlayingState else ("Retry" if self.last_error else "Play"))
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.set_status(f"Playing {self.playback_type} · Space to pause · F for fullscreen")
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self.save_watch_progress()

    def refresh_timeline(self):
        provider_seek = self.catchup and self.catchup.seek_step
        duration = self.catchup.duration_ms if provider_seek else self.player.duration()
        with QSignalBlocker(self.seek):
            self.seek.setRange(0, max(0, duration))
        self.seek.setEnabled(bool(self.is_archive and duration > 0 and not self.last_error
                                  and (provider_seek or self.player.isSeekable())))
        self.update_timeline_position(self.player.position())

    def update_timeline_position(self, position):
        if self.seek.isSliderDown():
            return
        with QSignalBlocker(self.seek):
            self.seek.setValue(position + self.catchup_offset_ms)
        self.show_seek_time(self.seek.value())

    def show_seek_time(self, position):
        if not self.is_archive:
            self.time_label.setText("LIVE")
        elif self.catchup:
            start = self.catchup.programme.start
            if self.seek.isSliderDown() and self.catchup.seek_step:
                target = max(start, self.catchup.start_at(position))
                position = int((target - start).total_seconds() * 1000)
            broadcast_time = start + timedelta(milliseconds=position)
            self.time_label.setText(f"{broadcast_time.astimezone():%H:%M:%S} · {format_position(position)}")
        else:
            self.time_label.setText(f"{format_position(position)} / {format_position(self.seek.maximum())}")

    def seek_to(self, position):
        if not self.seek.isEnabled() or self.last_error:
            return
        if self.catchup and self.catchup.seek_step:
            autoplay = (self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                        or self.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia)
            self.play_catchup(self.catchup, position, autoplay)
        elif self.player.isSeekable():
            self.player.setPosition(position)

    def position_changed(self, value):
        self.update_timeline_position(value)
        session = self.watch_session
        if session and session.resume_ms:
            # FFmpeg can report a duration and seekability while it is still
            # loading. Wait for the playback clock before requesting the seek.
            if value > 0 and self.player.isSeekable() and not self.resume_timer.isActive():
                self.resume_timer.start(0)
            return
        if (session and not session.completed
                and (value > 0 or (session.position_ms > 0 and self.player.playbackState() != QMediaPlayer.PlaybackState.StoppedState))):
            session.position_ms = value
            session.dirty = True
            if monotonic() - session.saved_at >= 5:
                self.save_watch_progress()

    def duration_changed(self, duration):
        self.refresh_timeline()
        if self.watch_session and duration > 0:
            self.watch_session.duration_ms = duration

    def apply_resume_position(self):
        session = self.watch_session
        if session and session.resume_ms > 0 and self.player.isSeekable() and self.player.duration() > 0:
            position, session.resume_ms = min(session.resume_ms, self.player.duration() - 1), 0
            self.player.setPosition(position)

    def media_status_changed(self, status):
        session = self.watch_session
        if (status == QMediaPlayer.MediaStatus.EndOfMedia and session
                and not session.completed and not session.resume_ms and session.position_ms > 0):
            session.completed = True
            session.position_ms = max(session.position_ms, session.duration_ms)
            session.dirty = True
            self.save_watch_progress()
        elif status == QMediaPlayer.MediaStatus.BufferedMedia and session and session.resume_ms and not self.player.isSeekable():
            self.set_status("This stream does not support seeking. Your saved position is still in Watch history.")

    def find_watch_entry(self, item):
        if self.source is None:
            return None
        try:
            return self.watch_history.find(self.source.key, item)
        except sqlite3.Error:
            self.set_status("Could not read saved watch progress.")
            return None

    def save_watch_progress(self):
        session = self.watch_session
        if session is None or not session.dirty:
            return
        session.saved_at = monotonic()
        try:
            self.watch_history.record(session)
        except sqlite3.Error:
            self.set_status("Could not save your watch position on this device.")
        else:
            session.dirty = False

    def finish_watch_session(self):
        self.resume_timer.stop()
        self.save_watch_progress()
        self.watch_session = None

    def stop_playback(self):
        self.finish_watch_session()
        self.history_request += 1
        self.last_play_request = None
        self.is_archive = False
        self.catchup, self.catchup_offset_ms = None, 0
        self.time_label.setToolTip("")
        self.player.stop()
        self.player.setSource(QUrl())
        self.refresh_timeline()

    def frame_decoded(self, frame):
        if frame.isValid():
            self.decoded_frames += 1

    def media_error(self, *_):
        self.finish_watch_session()
        self.last_error = "This stream could not load or stopped responding. Click Retry or choose another channel. The provider may limit active connections."
        self.pause.setText("Retry")
        self.refresh_timeline()
        self.set_status(self.last_error)

    def toggle_fullscreen(self):
        if self.pages.currentWidget() == self.live_page:
            self.video.toggle_fullscreen()

    def set_video_expanded(self, expanded):
        if self.pages.currentWidget() != self.live_page or expanded == self.video_expanded:
            return
        self.video_expanded = expanded
        self.sidebar.setVisible(not expanded)
        self.guide_panel.setVisible(not expanded and self.active_section == "live")
        self.expand_video_button.setText("Restore layout" if expanded else "Expand video")
        self.expand_video_button.setToolTip("Show the sidebar and return to the regular layout (Esc)" if expanded
                                            else "Give the video more space inside the app window")
        if not expanded and self.active_section == "live":
            self.channel_image_timer.start()

    def exit_video_view(self):
        if self.video.isFullScreen():
            self.video.leave_fullscreen()
        elif self.video_expanded:
            self.set_video_expanded(False)

    def playback_shortcut(self, action):
        if not isinstance(QApplication.focusWidget(), (QLineEdit, QComboBox, QSpinBox)):
            action()

    def refresh_guide(self):
        source, channels = self.source, list(self.channels)
        if source is None:
            return
        if source.kind == "demo":
            self.render_guide()
            self.set_status("Demo guide is ready. Select a date and replay a programme.")
            return
        if not source.epg:
            self.set_status("This source has no guide address. Reconnect with an XMLTV guide URL.")
            return
        self.refresh_button.setEnabled(False)
        self.set_status("Refreshing guide; previously saved history stays available…")
        def loaded(count):
            self.refresh_button.setEnabled(True)
            if self.source and self.source.key == source.key:
                self.render_guide()
                self.set_status(f"Guide refreshed · {count:,} listings read · Up to 14 days of local guide history retained")
        def failed(message):
            self.refresh_button.setEnabled(True)
            self.set_status(message + " Previously saved guide history is still available.")
        self.work(lambda: provider.refresh_guide(source, channels, self.store), loaded, failed)

    def fetch_channel_history(self):
        source, channel = self.source, self.selected_channel
        if source is None or channel is None or source.kind != "xtream":
            return
        self.history_button.setEnabled(False)
        self.set_status("Requesting this channel's archive schedule…")
        def loaded(count):
            self.history_button.setEnabled(True)
            if self.source and self.source.key == source.key:
                self.render_guide()
                self.set_status(f"Channel history updated · {count} listings received. Availability depends on your provider.")
        def failed(message):
            self.history_button.setEnabled(True)
            self.set_status(message + " This provider may not support channel history requests.")
        self.work(lambda: provider.archive_guide(source, channel, self.store), loaded, failed)

    def closeEvent(self, event):
        self.closing = True
        self.layout_settings.sync()
        self.video.leave_fullscreen()
        self.artwork.stop()
        self.multiview.stop_all()
        self.stop_playback()
        if self.jobs:
            self.hide()
            self.pool.waitForDone(35000)
        event.accept()

    def switch_section(self, section):
        self.last_error = ""
        self.video.leave_fullscreen()
        self.set_video_expanded(False)
        self.stop_playback()
        self.multiview.stop_all()
        self.active_section = section
        self.return_button.hide()
        self.guide_panel.setVisible(section == "live")
        live_filters = section in {"live", "multiview"}
        for widget in self.live_sidebar_widgets:
            widget.setVisible(live_filters)
        if live_filters:
            self.channel_image_timer.start()
        self.sidebar_space.setVisible(not live_filters)
        for key, button in self.navigation.items():
            button.setChecked(section == key)
        if section == "live":
            self.pages.setCurrentWidget(self.live_page)
            self.mode_badge.setText("3 DAYS OF CATCH-UP")
            self.heading.setText(self.selected_channel.name if self.selected_channel else "Make time for good television.")
            self.now_playing.setText("Choose a channel to watch.")
        elif section == "multiview":
            self.pages.setCurrentWidget(self.multiview)
            self.heading.setText("Multiview")
            self.mode_badge.setText("2 OR 4 LIVE CHANNELS")
            self.multiview.set_allowance(self.source.max_connections if self.source else None)
            self.set_status("Choose a channel in the sidebar, select a slot, then click Add selected channel.")
        elif section == "history":
            self.pages.setCurrentWidget(self.history_view)
            self.heading.setText("Watch history")
            self.mode_badge.setText("")
            self.show_watch_history()
        else:
            self.pages.setCurrentWidget(self.library)
            self.heading.setText("Movies" if section == "movies" else "Series")
            self.mode_badge.setText("ON DEMAND")
            self.library.set_kind(section)
            self.load_library()

    def add_multiview_channel(self):
        if self.selected_channel is None:
            self.set_status("Choose a live channel in the sidebar first.")
            return
        self.multiview.add_channel(self.selected_channel)

    def load_library(self, force=False):
        source, kind, epoch = self.source, self.active_section, self.source_epoch
        if kind not in {"movies", "series"}:
            return
        if source is None:
            self.library.set_error("Connect your provider or try the local demo first.")
            return
        if source.kind not in {"xtream", "demo"}:
            self.library.set_error("Connect an Xtream Codes account to browse Movies and Series.")
            return
        key = (epoch, kind)
        if key in self.library_cache and not force:
            self.library.set_titles(self.library_cache[key])
            return
        self.library.set_loading(f"Loading {kind} from your provider…")
        if key in self.library_requests:
            return
        self.library_requests.add(key)
        def loaded(titles):
            self.library_requests.discard(key)
            if epoch != self.source_epoch:
                return
            self.library_cache[key] = titles
            if self.active_section == kind:
                self.library.set_titles(titles)
                if not titles:
                    self.library.message.setText(f"Your provider returned no {kind} for this account.")
        def failed(message):
            self.library_requests.discard(key)
            if epoch == self.source_epoch and self.active_section == kind:
                self.library.set_error(message)
        channels = list(self.channels)
        self.work(lambda: catalog.demo_catalog(channels, kind) if source.kind == "demo" else catalog.load_catalog(source, kind), loaded, failed)

    def load_title_details(self, title):
        source, epoch = self.source, self.source_epoch
        if source is None:
            return
        key = (epoch, title.kind, title.key)

        def selected():
            item = self.library.selected_title
            return (epoch == self.source_epoch and self.active_section == title.kind
                    and self.pages.currentWidget() == self.library and item is not None and item.key == title.key)

        if key in self.detail_cache:
            self.library.show_details(*self.detail_cache[key])
            return
        self.library.detail_message.setText("Loading title details…")
        if key in self.detail_requests:
            return
        self.detail_requests.add(key)
        channels = list(self.channels)

        def load():
            if source.kind == "demo":
                return title, catalog.demo_episodes(channels) if title.kind == "series" else []
            if title.kind == "series":
                return catalog.load_series_details(source, title)
            return catalog.load_movie_details(source, title), []

        def loaded(details):
            self.detail_requests.discard(key)
            if epoch == self.source_epoch:
                self.detail_cache[key] = details
            if selected():
                self.library.show_details(*details)

        def failed(message):
            self.detail_requests.discard(key)
            if selected():
                self.library.detail_message.setText(message)
                self.library.open_button.setEnabled(True)
                self.library.update_play_actions()

        self.work(load, loaded, failed)

    def show_watch_history(self):
        if self.source is None:
            self.history_view.set_entries([], "Connect your source to see its watch history.")
            return
        try:
            entries = self.watch_history.recent(self.source.key)
        except sqlite3.Error:
            self.history_view.set_entries([], "Could not read watch history on this device.")
        else:
            self.history_view.set_entries(entries, "Movies and series episodes you play will appear here.")

    def start_on_demand(self, media, watch_item, resume_ms):
        self.multiview.stop_all()
        self.guide_panel.hide()
        self.pages.setCurrentWidget(self.live_page)
        destination = {"history": "Watch history", "movies": "Movies", "series": "Series"}[self.active_section]
        self.return_button.setText(f"← Back to {destination}")
        self.return_button.show()
        self.heading.setText(watch_item.label)
        self.play(media.url, watch_item.label, archive=True, kind="episode" if watch_item.episode_id else "movie",
                  watch_item=watch_item, resume_ms=resume_ms)

    def play_history_entry(self, entry, restart=False):
        source, epoch = self.source, self.source_epoch
        if source is None or self.pages.currentWidget() != self.history_view:
            return
        self.history_request += 1
        request = self.history_request
        item = entry.item
        kind = "series" if item.episode_id else "movies"
        title = Title(item.title_id, item.title, kind)
        cached_details = self.detail_cache.get((epoch, kind, item.title_id))
        cached_catalog = self.library_cache.get((epoch, kind))
        channels = list(self.channels)
        self.history_view.message.setText("Finding the title in your provider's library…")

        def load():
            if item.episode_id:
                if cached_details:
                    episodes = cached_details[1]
                else:
                    episodes = catalog.demo_episodes(channels) if source.kind == "demo" else catalog.load_episodes(source, title)
                if match := next((episode for episode in episodes if episode.key == item.episode_id), None):
                    return match
            else:
                if cached_details and cached_details[0].url:
                    return cached_details[0]
                titles = cached_catalog
                if titles is None:
                    titles = catalog.demo_catalog(channels, kind) if source.kind == "demo" else catalog.load_catalog(source, kind)
                if match := next((movie for movie in titles if movie.key == item.title_id), None):
                    return catalog.resolve_movie(source, match)
            raise provider.ProviderError("This title is no longer available in your provider's library.")

        def pending():
            return (epoch == self.source_epoch and request == self.history_request
                    and self.pages.currentWidget() == self.history_view)

        def ready(media):
            if pending():
                self.start_on_demand(media, item, 0 if restart else entry.resume_ms)

        def failed(message):
            if pending():
                self.history_view.message.setText(message)

        self.work(load, ready, failed)

    def play_library_item(self, item, restart=False):
        source, epoch, kind = self.source, self.source_epoch, self.active_section
        title = self.library.selected_title
        if source is None or title is None:
            return
        watch_item = WatchItem.from_title(title, item if isinstance(item, Episode) else None)
        entry = self.find_watch_entry(watch_item) if not restart else None

        def ready(media):
            if epoch != self.source_epoch or self.active_section != kind or self.pages.currentWidget() != self.library:
                return
            self.start_on_demand(media, watch_item, entry.resume_ms if entry else 0)

        if isinstance(item, Title) and item.needs_info and source.kind == "xtream":
            self.set_status("Loading movie playback details…")
            def play_resolved(media):
                if self.library.selected_title == item and self.pages.currentWidget() == self.library:
                    ready(media)
            self.work(lambda: catalog.resolve_movie(source, item), play_resolved, self.set_status)
        else:
            ready(item)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "channel_image_timer"):
            self.channel_image_timer.start()

    def load_channel_artwork(self):
        if self.closing:
            return
        for row in visible_rows(self.channel_list, 62):
            item = self.channel_list.item(row)
            channel = item.data(Qt.ItemDataRole.UserRole)
            if channel and channel.logo_url:
                if pixmap := self.artwork.request(channel.logo_url, priority=True):
                    item.setIcon(thumbnail(pixmap, QSize(40, 40)))

    def channel_artwork_ready(self, url, pixmap):
        if self.closing:
            return
        for row in visible_rows(self.channel_list, 62):
            item = self.channel_list.item(row)
            channel = item.data(Qt.ItemDataRole.UserRole)
            if channel and channel.logo_url == url:
                item.setIcon(thumbnail(pixmap, QSize(40, 40)))
