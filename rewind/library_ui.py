"""Poster gallery and title details for the on-demand library."""

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListView, QListWidget, QListWidgetItem, QProgressBar, QPushButton, QScrollArea,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .artwork import placeholder, thumbnail
from .watch_history import WatchItem, format_position


def detail_label(text="", style=""):
    label = QLabel(text)
    label.setObjectName(style)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class LibraryWidget(QWidget):
    play_requested = Signal(object, bool)
    title_selected = Signal(object)
    reload_requested = Signal()
    PAGE_SIZE = 100
    POSTER_SIZE = QSize(154, 231)
    TILE_SIZE = QSize(174, 282)
    COVER_SIZE = QSize(210, 315)

    def __init__(self, parent=None, artwork=None, watch_entry=None):
        super().__init__(parent)
        self.artwork = artwork
        self.watch_entry = watch_entry
        self.cover_url = ""
        self.kind = "movies"
        self.titles, self.filtered, self.episodes = [], [], []
        self.selected_title = None
        self.page = 0
        layout = QVBoxLayout(self)
        self.views = QStackedWidget()
        layout.addWidget(self.views)
        self.build_gallery()
        self.build_details()
        if self.artwork:
            self.artwork.ready.connect(self.artwork_ready)
        self.set_kind("movies")

    def build_gallery(self):
        self.gallery = QWidget()
        layout = QVBoxLayout(self.gallery)
        layout.setContentsMargins(0, 0, 0, 0)
        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search titles…")
        self.search.setClearButtonEnabled(True)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(180)
        self.debounce.timeout.connect(self.apply_filter)
        self.search.textChanged.connect(lambda: self.debounce.start())
        toolbar.addWidget(self.search, 1)
        self.categories = QComboBox()
        self.categories.addItem("All categories")
        self.categories.currentTextChanged.connect(self.apply_filter)
        toolbar.addWidget(self.categories)
        self.reload = QPushButton("Reload library")
        self.reload.clicked.connect(self.reload_requested)
        toolbar.addWidget(self.reload)
        layout.addLayout(toolbar)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.message = detail_label()
        layout.addWidget(self.message)
        self.title_list = QListWidget()
        self.title_list.setObjectName("posterGallery")
        self.title_list.setViewMode(QListView.ViewMode.IconMode)
        self.title_list.setResizeMode(QListView.ResizeMode.Adjust)
        self.title_list.setMovement(QListView.Movement.Static)
        self.title_list.setUniformItemSizes(True)
        self.title_list.setWordWrap(True)
        self.title_list.setGridSize(self.TILE_SIZE)
        self.title_list.setIconSize(self.POSTER_SIZE)
        self.title_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.title_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.title_list.itemClicked.connect(self.select_title)
        self.title_list.itemActivated.connect(self.select_title)
        layout.addWidget(self.title_list, 1)
        self.image_timer = QTimer(self)
        self.image_timer.setSingleShot(True)
        self.image_timer.setInterval(30)
        self.image_timer.timeout.connect(self.load_artwork)
        self.title_list.verticalScrollBar().valueChanged.connect(lambda *_: self.image_timer.start())
        pagination = QHBoxLayout()
        self.previous = QPushButton("Previous")
        self.previous.clicked.connect(lambda: self.move_page(-1))
        pagination.addWidget(self.previous)
        self.count = QLabel("0 titles")
        pagination.addWidget(self.count, 1, Qt.AlignmentFlag.AlignCenter)
        self.next = QPushButton("Next")
        self.next.clicked.connect(lambda: self.move_page(1))
        pagination.addWidget(self.next)
        layout.addLayout(pagination)
        self.views.addWidget(self.gallery)

    def build_details(self):
        self.details = QWidget()
        layout = QVBoxLayout(self.details)
        layout.setContentsMargins(0, 0, 0, 0)
        actions = QHBoxLayout()
        self.back_button = QPushButton("← Back to titles")
        self.back_button.clicked.connect(self.show_gallery)
        actions.addWidget(self.back_button)
        actions.addStretch(1)
        self.restart = QPushButton("Start over")
        self.restart.clicked.connect(lambda: self.request_play(True))
        self.restart.hide()
        actions.addWidget(self.restart)
        self.open_button = QPushButton("Play movie")
        self.open_button.setObjectName("primary")
        self.open_button.clicked.connect(lambda: self.request_play(False))
        actions.addWidget(self.open_button)
        self.episode_play = QPushButton("Play episode")
        self.episode_play.setObjectName("primary")
        self.episode_play.clicked.connect(lambda: self.request_play(False))
        actions.addWidget(self.episode_play)
        layout.addLayout(actions)
        self.detail_message = detail_label(style="muted")
        layout.addWidget(self.detail_message)
        self.detail_scroll = QScrollArea()
        self.detail_scroll.setWidgetResizable(True)
        self.detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(self.detail_scroll, 1)
        content = QWidget()
        self.detail_scroll.setWidget(content)
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 0, 12, 0)
        row.setSpacing(20)
        self.detail_cover = QLabel()
        self.detail_cover.setFixedSize(self.COVER_SIZE)
        self.detail_cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.detail_cover, 0, Qt.AlignmentFlag.AlignTop)
        metadata = QVBoxLayout()
        metadata.setSpacing(10)
        self.detail_title = detail_label(style="heading")
        self.detail_year = detail_label(style="muted")
        self.detail_rating = detail_label(style="accent")
        self.detail_cast = detail_label()
        self.detail_plot = detail_label()
        for widget in (self.detail_title, self.detail_year, self.detail_rating,
                       detail_label("Synopsis", "eyebrow"), self.detail_plot,
                       detail_label("Cast", "eyebrow"), self.detail_cast):
            metadata.addWidget(widget)
        self.series_panel = QWidget()
        episodes = QVBoxLayout(self.series_panel)
        episodes.setContentsMargins(0, 6, 0, 0)
        self.seasons = QComboBox()
        self.seasons.currentIndexChanged.connect(self.render_episodes)
        episodes.addWidget(self.seasons)
        self.episode_list = QListWidget()
        self.episode_list.setMinimumHeight(160)
        self.episode_list.currentItemChanged.connect(self.select_episode)
        self.episode_list.itemDoubleClicked.connect(lambda _: self.request_play(False))
        episodes.addWidget(self.episode_list)
        self.episode_plot = detail_label(style="muted")
        episodes.addWidget(self.episode_plot)
        metadata.addWidget(self.series_panel)
        metadata.addStretch(1)
        row.addLayout(metadata, 1)
        self.views.addWidget(self.details)

    def set_kind(self, kind):
        self.kind = kind
        self.back_button.setText("← Back to Movies" if kind == "movies" else "← Back to Series")
        self.poster_placeholder = placeholder(self.COVER_SIZE, "MOVIE" if kind == "movies" else "SERIES")
        self.tile_placeholder = thumbnail(self.poster_placeholder, self.POSTER_SIZE)
        self.debounce.stop()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.open_button.setVisible(kind == "movies")
        self.episode_play.setVisible(kind == "series")
        self.series_panel.setVisible(kind == "series")
        self.set_titles([])

    def set_loading(self, message):
        self.message.setText(message)
        self.progress.show()
        self.reload.setEnabled(False)

    def set_error(self, message):
        self.progress.hide()
        self.reload.setEnabled(True)
        self.message.setText(message)

    def set_titles(self, titles):
        self.titles = titles
        self.categories.blockSignals(True)
        self.categories.clear()
        self.categories.addItems(["All categories"] + sorted({item.category for item in titles}))
        self.categories.blockSignals(False)
        self.progress.hide()
        self.reload.setEnabled(True)
        self.message.setText(f"{len(titles):,} {'movies' if self.kind == 'movies' else 'series'}")
        self.apply_filter()

    def apply_filter(self, *_):
        query, category = self.search.text().casefold(), self.categories.currentText()
        self.filtered = [title for title in self.titles if query in title.name.casefold()
                         and category in {"All categories", title.category}]
        self.page = 0
        self.render_page()

    def move_page(self, step):
        maximum = max(0, (len(self.filtered) - 1) // self.PAGE_SIZE)
        self.page = max(0, min(maximum, self.page + step))
        self.render_page()

    def show_gallery(self):
        self.selected_title = None
        self.cover_url = ""
        self.views.setCurrentWidget(self.gallery)
        self.title_list.setFocus()
        self.image_timer.start()

    def render_page(self):
        self.show_gallery()
        self.title_list.clear()
        start = self.page * self.PAGE_SIZE
        for title in self.filtered[start:start + self.PAGE_SIZE]:
            item = QListWidgetItem(self.tile_placeholder, title.name)
            item.setData(Qt.ItemDataRole.UserRole, title)
            item.setToolTip(title.name)
            self.title_list.addItem(item)
        self.previous.setEnabled(self.page > 0)
        self.next.setEnabled(start + self.PAGE_SIZE < len(self.filtered))
        first = start + 1 if self.filtered else 0
        self.count.setText(f"{first}–{min(start + self.PAGE_SIZE, len(self.filtered))} of {len(self.filtered):,} titles")

    def select_title(self, item):
        if self.views.currentWidget() != self.gallery:
            return
        self.selected_title = item.data(Qt.ItemDataRole.UserRole)
        self.detail_message.clear()
        self.set_episodes([])
        self.open_button.setEnabled(not self.selected_title.needs_info)
        self.update_play_actions()
        self.display_metadata(self.selected_title)
        self.views.setCurrentWidget(self.details)
        self.detail_scroll.verticalScrollBar().setValue(0)
        self.back_button.setFocus()
        self.title_selected.emit(self.selected_title)

    def display_metadata(self, title):
        self.detail_title.setText(title.name)
        self.detail_year.setText(" · ".join(value for value in (title.year, title.category) if value))
        self.detail_rating.setText(f"Rating  {title.rating:.1f} / 10" if title.rating is not None else "Rating unavailable")
        self.detail_plot.setText(title.plot or "No synopsis supplied.")
        self.detail_cast.setText(title.cast or "No cast supplied.")
        if self.cover_url != title.image_url or not self.cover_url:
            self.cover_url = title.image_url
            self.detail_cover.setPixmap(self.poster_placeholder)
            if self.artwork and self.cover_url:
                if pixmap := self.artwork.request(self.cover_url, priority=True):
                    self.show_cover(pixmap)

    def show_details(self, title, episodes):
        self.selected_title = title
        self.display_metadata(title)
        self.open_button.setEnabled(True)
        self.set_episodes(episodes)
        self.update_play_actions()
        self.detail_message.setText("No episodes were returned for this series." if self.kind == "series" and not episodes else "")

    def selected_media(self):
        if self.kind == "movies":
            return self.selected_title
        item = self.episode_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def update_play_actions(self):
        media = self.selected_media()
        entry = None
        if self.watch_entry and self.selected_title and media is not None:
            episode = media if self.kind == "series" else None
            entry = self.watch_entry(WatchItem.from_title(self.selected_title, episode))
        button = self.open_button if self.kind == "movies" else self.episode_play
        text = "Play movie" if self.kind == "movies" else "Play episode"
        if entry and entry.resume_ms:
            text = f"Resume at {format_position(entry.resume_ms)}"
        button.setText(text)
        self.restart.setVisible(bool(entry and entry.resume_ms and button.isEnabled()))

    def request_play(self, restart):
        if (media := self.selected_media()) is not None:
            self.play_requested.emit(media, restart)

    def set_episodes(self, episodes):
        self.episodes = episodes
        self.series_panel.setVisible(self.kind == "series" and bool(episodes))
        self.seasons.blockSignals(True)
        self.seasons.clear()
        for season in sorted({episode.season for episode in episodes}):
            self.seasons.addItem(f"Season {season}", season)
        self.seasons.blockSignals(False)
        self.render_episodes()

    def render_episodes(self, *_):
        self.episode_list.clear()
        self.episode_play.setEnabled(False)
        self.episode_plot.clear()
        season = self.seasons.currentData()
        for episode in self.episodes:
            if episode.season == season:
                item = QListWidgetItem(f"{episode.number:02d} · {episode.name}")
                item.setData(Qt.ItemDataRole.UserRole, episode)
                self.episode_list.addItem(item)
        self.update_play_actions()

    def select_episode(self, item, _previous=None):
        self.episode_play.setEnabled(item is not None)
        episode = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        self.episode_plot.setText(episode.plot if episode else "")
        self.update_play_actions()

    def show_cover(self, pixmap):
        self.detail_cover.setPixmap(pixmap.scaled(self.COVER_SIZE, Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))

    def visible_tiles(self):
        if self.title_list.isVisible():
            viewport = self.title_list.viewport().rect()
            for index in range(self.title_list.count()):
                item = self.title_list.item(index)
                if viewport.intersects(self.title_list.visualItemRect(item)):
                    yield item, item.data(Qt.ItemDataRole.UserRole)

    def load_artwork(self):
        if self.artwork:
            for item, title in self.visible_tiles():
                if title.image_url and (pixmap := self.artwork.request(title.image_url, priority=True)):
                    item.setIcon(thumbnail(pixmap, self.POSTER_SIZE))

    def artwork_ready(self, url, pixmap):
        if self.cover_url == url:
            self.show_cover(pixmap)
        for item, title in self.visible_tiles():
            if title.image_url == url:
                item.setIcon(thumbnail(pixmap, self.POSTER_SIZE))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "image_timer"):
            self.image_timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        self.image_timer.start()
