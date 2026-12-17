"""Reusable Qt docking workspace for Kantan Deskpet windows."""

from localization import bind
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from ui_icons import decorate_button, icon
from PySide6.QtWidgets import QDockWidget, QHBoxLayout, QLabel, QMainWindow, QScrollArea, QToolButton, QVBoxLayout, QWidget


LAYOUT_VERSION = 1


class DockScrollArea(QScrollArea):
    """Let a vertical stack shrink without losing access to timeline commands."""
    def __init__(self, content):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidget(content)
        self.side = False

    def minimumSizeHint(self):
        size = self.widget().minimumSizeHint()
        if self.side:
            return QSize(size.width() + self.verticalScrollBar().sizeHint().width(),
                         min(135, size.height()))
        return size

    def sizeHint(self):
        return self.widget().sizeHint().expandedTo(self.minimumSizeHint())


class Panel(QDockWidget):
    def __init__(self, title, window, area):
        super().__init__(title, window)
        self.setObjectName(title)
        header = QWidget(self)
        header.setObjectName("dockHeader")
        row = QHBoxLayout(header)
        row.setContentsMargins(8, 2, 3, 2)
        row.setSpacing(1)
        bind(self, "setWindowTitle", title)
        label = bind(QLabel(header), "setText", title)
        label.setObjectName("dockName")
        label.setAttribute(Qt.WA_TransparentForMouseEvents)
        row.addWidget(label, 1)
        self.pin = QToolButton(header)
        self.pin.setCheckable(True)
        self.pin.setToolTip("Pin panel")
        self.pin.toggled.connect(self.set_pinned)
        self.float_button = QToolButton(header)
        decorate_button(self.float_button, "panels-top-left", "Float or dock panel")
        self.float_button.clicked.connect(lambda: self.setFloating(not self.isFloating()))
        self.close_button = QToolButton(header)
        self.close_button.setText("×")
        bind(self.close_button, "setToolTip", "Close panel")
        bind(self.close_button, "setAccessibleName", "Close panel")
        self.close_button.clicked.connect(self.hide)
        for control in (self.pin, self.float_button, self.close_button):
            control.setObjectName("small")
            control.setFixedSize(22, 22)
            row.addWidget(control)
        self.setTitleBarWidget(header)
        body = QWidget(self)
        body.setObjectName("panel")
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(8, 7, 8, 7)
        self.body.setSpacing(5)
        self.setWidget(body)
        window.addDockWidget(area, self)
        self.set_pinned(False)

    def set_pinned(self, pinned):
        if pinned and self.isFloating():
            self.setFloating(False)
        flags = QDockWidget.DockWidgetClosable
        if not pinned:
            flags |= QDockWidget.DockWidgetFloatable | QDockWidget.DockWidgetMovable
        self.setFeatures(flags)
        decorate_button(self.pin, "pin-off" if pinned else "pin", "Unpin panel" if pinned else "Pin panel")
        self.float_button.setEnabled(not pinned)


class DockWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.panels = []
        self._default_state = None
        QGuiApplication.instance().screenRemoved.connect(self._recover_offscreen_floats)
        self.setDockOptions(QMainWindow.AllowTabbedDocks | QMainWindow.AllowNestedDocks |
                            QMainWindow.AnimatedDocks)

    def panel(self, title, area):
        dock = Panel(title, self, area)
        self.panels.append(dock)
        dock.topLevelChanged.connect(lambda floating, d=dock: self._recover_float(d) if floating else None)
        return dock.body

    def build_panel_menu(self):
        menu = bind(self.menuBar().addMenu("Panels"), "setTitle", "Panels")
        for dock in self.panels:
            menu.addAction(dock.toggleViewAction())
        menu.addSeparator()
        reset = menu.addAction(icon("rotate-ccw"), "Reset panel layout")
        bind(reset, "setText", "Reset panel layout")
        reset.triggered.connect(self.reset_layout)
        return menu

    def prepare_layout(self, settings):
        """Set size constraints before Qt allocates space for saved docks."""

    def restore_workspace(self, settings, prefix):
        self._default_state = self.saveState(LAYOUT_VERSION)
        settings.beginGroup(prefix.rstrip("/"))
        try:
            version = settings.value("version", 0, type=int)
            if version == LAYOUT_VERSION:
                geo, state = settings.value("geometry"), settings.value("layout")
                if geo:
                    self.restoreGeometry(geo)
                if state:
                    self.prepare_layout(settings)
                    if not self.restoreState(state, LAYOUT_VERSION):
                        self.reset_layout()
                        return
                for dock in self.panels:
                    dock.pin.setChecked(settings.value("pins/" + dock.objectName(), False, type=bool))
        finally:
            settings.endGroup()
        QTimer.singleShot(0, self._recover_offscreen_floats)

    def save_workspace(self, settings, prefix):
        settings.beginGroup(prefix.rstrip("/"))
        try:
            settings.setValue("version", LAYOUT_VERSION)
            settings.setValue("geometry", self.saveGeometry())
            settings.setValue("layout", self.saveState(LAYOUT_VERSION))
            for dock in self.panels:
                settings.setValue("pins/" + dock.objectName(), dock.pin.isChecked())
        finally:
            settings.endGroup()

    def reset_layout(self):
        for dock in self.panels:
            dock.pin.setChecked(False)
        if self._default_state:
            self.restoreState(self._default_state, LAYOUT_VERSION)
        for dock in self.panels:
            dock.show()
        self._recover_offscreen_floats()

    def _recover_float(self, dock):
        QTimer.singleShot(0, dock, lambda: self._ensure_on_screen(dock))

    def _recover_offscreen_floats(self):
        for dock in self.panels:
            if dock.isFloating():
                self._ensure_on_screen(dock)

    @staticmethod
    def _ensure_on_screen(dock):
        if not dock.isFloating():
            return
        rect = dock.frameGeometry()
        screens = QGuiApplication.screens()
        header = rect.adjusted(0, 0, 0, 28 - rect.height())
        if not screens or any(screen.availableGeometry().intersected(header).width() >= 80 for screen in screens):
            return
        area = QGuiApplication.primaryScreen().availableGeometry()
        rect.moveTopLeft(area.topLeft())
        dock.move(rect.topLeft())

