"""Recently watched films and episodes with resume and replay actions."""

from datetime import datetime

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

from .library_ui import detail_label
from .watch_history import format_position


class WatchHistoryWidget(QWidget):
    play_requested = Signal(object, bool)

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.message = detail_label(style="muted")
        layout.addWidget(self.message)
        self.entries = QListWidget()
        self.entries.currentItemChanged.connect(self.update_actions)
        self.entries.itemActivated.connect(lambda _: self.request_play(False))
        layout.addWidget(self.entries, 1)
        actions = QHBoxLayout()
        actions.addStretch(1)
        self.restart = QPushButton("Start over")
        self.restart.clicked.connect(lambda: self.request_play(True))
        actions.addWidget(self.restart)
        self.resume = QPushButton("Resume")
        self.resume.setObjectName("primary")
        self.resume.clicked.connect(lambda: self.request_play(False))
        actions.addWidget(self.resume)
        layout.addLayout(actions)
        self.update_actions()

    def set_entries(self, entries, empty_message):
        self.entries.clear()
        for entry in entries:
            if entry.completed:
                progress = "Watched"
            else:
                progress = f"Stopped at {format_position(entry.position_ms)}"
                if entry.duration_ms:
                    progress += f" of {format_position(entry.duration_ms)}"
            watched = datetime.fromtimestamp(entry.watched_at / 1_000_000_000)
            item = QListWidgetItem(f"{entry.item.label}\n{progress}  ·  {watched:%d %b %Y, %H:%M}")
            item.setSizeHint(QSize(80, 58))
            item.setToolTip(entry.item.label)
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.entries.addItem(item)
        self.message.setText("" if entries else empty_message)
        if entries:
            self.entries.setCurrentRow(0)
        self.update_actions()

    def selected_entry(self):
        item = self.entries.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def update_actions(self, *_):
        entry = self.selected_entry()
        self.resume.setEnabled(entry is not None)
        if entry and entry.completed:
            text = "Play again"
        else:
            text = "Resume" if not entry or entry.resume_ms else "Play"
        self.resume.setText(text)
        self.restart.setVisible(bool(entry and entry.resume_ms))

    def request_play(self, restart):
        if entry := self.selected_entry():
            self.play_requested.emit(entry, restart)
