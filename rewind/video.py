"""Video-only fullscreen that keeps the same player and stream connection."""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QPushButton, QSlider, QStyle, QStyleOptionSlider


class TimelineSlider(QSlider):
    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setTracking(False)
        self.setAccessibleName("Playback position")
        self.drag_offset = 0

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        handle = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self)
        point = event.position().toPoint()
        self.drag_offset = point.x() - handle.x() if handle.contains(point) else handle.width() // 2
        self.setSliderDown(True)
        self.move_thumb(point.x())
        event.accept()

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self.move_thumb(event.position().toPoint().x())
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.isSliderDown():
            self.move_thumb(event.position().toPoint().x())
            self.setSliderDown(False)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def move_thumb(self, x):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        style = self.style()
        control = QStyle.ComplexControl.CC_Slider
        groove = style.subControlRect(control, option, QStyle.SubControl.SC_SliderGroove, self)
        handle = style.subControlRect(control, option, QStyle.SubControl.SC_SliderHandle, self)
        self.setSliderPosition(QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), x - groove.x() - self.drag_offset,
            max(1, groove.width() - handle.width()), option.upsideDown))


class VideoWidget(QVideoWidget):
    pause_requested = Signal()
    volume_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Double-click or press F for full screen. Escape returns; Space pauses.")
        self.exit_button = QPushButton("Exit full screen (Esc)", self)
        # QVideoWidget renders through a native child window. A plain child
        # button can sit behind that surface even when isVisible() is true.
        self.exit_button.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                                        Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.exit_button.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.exit_button.setStyleSheet("background: #232e3a; color: #e8edf2; border: 1px solid #6b7f90; border-radius: 6px; padding: 9px 14px;")
        self.exit_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.exit_button.clicked.connect(self.leave_fullscreen)
        self.exit_button.hide()
        self.fullScreenChanged.connect(self.fullscreen_changed)

    def toggle_fullscreen(self):
        self.setFullScreen(not self.isFullScreen())
        self.setFocus()

    def leave_fullscreen(self):
        if self.isFullScreen():
            self.setFullScreen(False)

    def fullscreen_changed(self, active):
        self.exit_button.setVisible(active)
        self.position_button()
        if active:
            self.exit_button.raise_()

    def position_button(self):
        self.exit_button.adjustSize()
        self.exit_button.move(self.mapToGlobal(QPoint(max(8, self.width() - self.exit_button.width() - 16), 16)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "exit_button"):
            self.position_button()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_fullscreen()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key in {Qt.Key.Key_F, Qt.Key.Key_F11}:
            self.toggle_fullscreen()
        elif key == Qt.Key.Key_Escape and self.isFullScreen():
            self.leave_fullscreen()
        elif key == Qt.Key.Key_Space:
            self.pause_requested.emit()
        elif key in {Qt.Key.Key_Up, Qt.Key.Key_Down}:
            self.volume_requested.emit(5 if key == Qt.Key.Key_Up else -5)
        else:
            super().keyPressEvent(event)
            return
        event.accept()
