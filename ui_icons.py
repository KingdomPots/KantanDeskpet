"""Bundled Lucide icons and consistent native command controls."""
from localization import bind
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QPushButton, QToolButton

ASSETS = Path(__file__).parent / "icons" / "lucide"
ICON_SIZE = QSize(16, 16)


@lru_cache(maxsize=None)
def icon(name, color="#dce6e4"):
    source = (ASSETS / f"{name}.svg").read_bytes()
    renderer = QSvgRenderer(source.replace(b"currentColor", color.encode("ascii")))
    asset = QIcon()
    for scale in (1, 2, 3):
        size = 16 * scale
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        asset.addPixmap(pixmap)
    return asset


def decorate_button(control, name, label, tooltip=None, color="#dce6e4"):
    control.setIcon(icon(name, color))
    control.setIconSize(ICON_SIZE)
    bind(control, "setText", label)
    bind(control, "setAccessibleName", label)
    bind(control, "setToolTip", tooltip or label)
    return control


def command_button(label, fn, layout, name=None, *, compact=False, tooltip=None, color="#dce6e4"):
    control = QToolButton() if compact else QPushButton(label)
    if compact:
        control.setObjectName("iconCommand")
        control.setToolButtonStyle(Qt.ToolButtonIconOnly)
    if name:
        decorate_button(control, name, label, tooltip, color)
    elif tooltip:
        bind(control, "setToolTip", tooltip)
    control.clicked.connect(lambda checked=False: fn())
    layout.addWidget(control)
    return control
