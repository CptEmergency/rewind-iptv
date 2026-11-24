"""Searchable, paged movie/series browsing with seasons and episode selection."""

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QProgressBar, QPushButton, QSplitter, QVBoxLayout, QWidget
from .artwork import placeholder, thumbnail, visible_rows


class LibraryWidget(QWidget):
    play_requested = Signal(object)
    series_requested = Signal(object)
    reload_requested = Signal()
    PAGE_SIZE = 100

    def __init__(self, parent=None, artwork=None):
        super().__init__(parent)
        self.artwork = artwork
        self.cover_url = ""
        self.poster_placeholder = placeholder(QSize(132, 198), "MOVIE")
        self.kind = "movies"
        self.titles, self.filtered, self.episodes = [], [], []
        self.selected_title = None
        self.page = 0
        layout = QVBoxLayout(self)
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
        self.reload.clicked.connect(lambda: self.reload_requested.emit())
        toolbar.addWidget(self.reload)
        layout.addLayout(toolbar)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.message = QLabel("Connect your provider to browse this library.")
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        columns = QSplitter(Qt.Orientation.Horizontal)
        self.title_list = QListWidget()
        self.title_list.setIconSize(QSize(58, 86))
        self.image_timer = QTimer(self)
        self.image_timer.setSingleShot(True)
        self.image_timer.setInterval(30)
        self.image_timer.timeout.connect(self.load_artwork)
        self.title_list.verticalScrollBar().valueChanged.connect(lambda *_: self.image_timer.start())
        if self.artwork:
            self.artwork.ready.connect(self.artwork_ready)
        self.title_list.currentItemChanged.connect(self.select_title)
        self.title_list.itemDoubleClicked.connect(lambda _: self.activate_title())
        columns.addWidget(self.title_list)
        details = QWidget()
        box = QVBoxLayout(details)
        header = QHBoxLayout()
        self.detail_cover = QLabel()
        self.detail_cover.setFixedSize(132, 198)
        self.detail_cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_cover.setPixmap(self.poster_placeholder)
        header.addWidget(self.detail_cover, 0, Qt.AlignmentFlag.AlignTop)
        metadata = QVBoxLayout()
        self.detail_title = QLabel("Choose a title")
        self.detail_title.setObjectName("heading")
        self.detail_title.setWordWrap(True)
        self.detail_title.setTextFormat(Qt.TextFormat.PlainText)
        metadata.addWidget(self.detail_title)
        self.detail_plot = QLabel("")
        self.detail_plot.setWordWrap(True)
        self.detail_plot.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_plot.setMaximumHeight(130)
        metadata.addWidget(self.detail_plot)
        self.open_button = QPushButton("Play movie")
        self.open_button.setObjectName("primary")
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self.activate_title)
        metadata.addWidget(self.open_button)
        metadata.addStretch(1)
        header.addLayout(metadata, 1)
        box.addLayout(header)
        self.seasons = QComboBox()
        self.seasons.currentIndexChanged.connect(self.render_episodes)
        box.addWidget(self.seasons)
        self.episode_list = QListWidget()
        self.episode_list.currentItemChanged.connect(self.select_episode)
        self.episode_list.itemDoubleClicked.connect(lambda _: self.play_episode())
        box.addWidget(self.episode_list, 1)
        self.episode_play = QPushButton("Play episode")
        self.episode_play.setObjectName("primary")
        self.episode_play.clicked.connect(self.play_episode)
        self.episode_play.setEnabled(False)
        box.addWidget(self.episode_play)
        self.movie_space = QWidget()
        box.addWidget(self.movie_space, 1)
        columns.addWidget(details)
        columns.setSizes([450, 400])
        layout.addWidget(columns, 1)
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
        self.set_kind("movies")

    def set_kind(self, kind):
        self.kind = kind
        self.poster_placeholder = placeholder(QSize(132, 198), "MOVIE" if kind == "movies" else "SERIES")
        self.debounce.stop()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.open_button.setText("Play movie" if kind == "movies" else "Open series")
        for widget in (self.seasons, self.episode_list, self.episode_play):
            widget.setVisible(kind == "series")
        self.movie_space.setVisible(kind == "movies")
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
        self.message.setText(f"{len(titles):,} {'movies' if self.kind == 'movies' else 'series'} · Choose a title to continue.")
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

    def render_page(self):
        self.title_list.clear()
        self.selected_title = None
        self.open_button.setEnabled(False)
        self.detail_title.setText("Choose a title")
        self.detail_plot.clear()
        self.cover_url = ""
        self.detail_cover.setPixmap(self.poster_placeholder)
        self.set_episodes([])
        start = self.page * self.PAGE_SIZE
        for title in self.filtered[start:start + self.PAGE_SIZE]:
            item = QListWidgetItem(title.name + "\n" + " · ".join(value for value in (title.year, title.category) if value))
            item.setData(Qt.ItemDataRole.UserRole, title)
            item.setSizeHint(QSize(320, 100))
            item.setIcon(thumbnail(self.poster_placeholder, QSize(58, 86)))
            self.title_list.addItem(item)
        self.previous.setEnabled(self.page > 0)
        self.next.setEnabled(start + self.PAGE_SIZE < len(self.filtered))
        self.count.setText(f"{start + 1 if self.filtered else 0}–{min(start + self.PAGE_SIZE, len(self.filtered))} of {len(self.filtered):,} titles")
        self.image_timer.start()

    def select_title(self, item, _previous=None):
        if item is None:
            return
        self.selected_title = item.data(Qt.ItemDataRole.UserRole)
        self.cover_url = self.selected_title.image_url
        self.detail_cover.setPixmap(self.poster_placeholder)
        if self.artwork and self.cover_url:
            if pixmap := self.artwork.request(self.cover_url, priority=True):
                self.show_cover(pixmap)
        self.detail_title.setText(self.selected_title.name)
        self.detail_plot.setText(self.selected_title.plot[:1500] or "No description supplied by the provider.")
        self.set_episodes([])
        self.open_button.setEnabled(True)

    def activate_title(self):
        if self.selected_title:
            (self.play_requested if self.kind == "movies" else self.series_requested).emit(self.selected_title)

    def set_episodes(self, episodes):
        self.episodes = episodes
        self.seasons.blockSignals(True)
        self.seasons.clear()
        for season in sorted({episode.season for episode in episodes}):
            self.seasons.addItem(f"Season {season}", season)
        self.seasons.blockSignals(False)
        self.render_episodes()

    def render_episodes(self, *_):
        self.episode_list.clear()
        self.episode_play.setEnabled(False)
        season = self.seasons.currentData()
        for episode in self.episodes:
            if episode.season == season:
                item = QListWidgetItem(f"{episode.number:02d} · {episode.name}")
                item.setData(Qt.ItemDataRole.UserRole, episode)
                self.episode_list.addItem(item)

    def select_episode(self, item, _previous=None):
        self.episode_play.setEnabled(item is not None)
        if item:
            episode = item.data(Qt.ItemDataRole.UserRole)
            self.detail_plot.setText(episode.plot[:1500] or "No episode description supplied by the provider.")

    def play_episode(self):
        if item := self.episode_list.currentItem():
            self.play_requested.emit(item.data(Qt.ItemDataRole.UserRole))

    def show_cover(self, pixmap):
        self.detail_cover.setPixmap(pixmap.scaled(self.detail_cover.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))

    def load_artwork(self):
        if not self.artwork:
            return
        for row in visible_rows(self.title_list, 100):
            item = self.title_list.item(row)
            title = item.data(Qt.ItemDataRole.UserRole)
            if title.image_url:
                if pixmap := self.artwork.request(title.image_url, priority=True):
                    item.setIcon(thumbnail(pixmap, QSize(58, 86)))

    def artwork_ready(self, url, pixmap):
        if self.cover_url == url:
            self.show_cover(pixmap)
        for row in visible_rows(self.title_list, 100):
            item = self.title_list.item(row)
            title = item.data(Qt.ItemDataRole.UserRole)
            if title.image_url == url:
                item.setIcon(thumbnail(pixmap, QSize(58, 86)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "image_timer"):
            self.image_timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        self.image_timer.start()
