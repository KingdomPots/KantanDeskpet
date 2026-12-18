"""Layout stress checks. Run in a fresh process for each QT_SCALE_FACTOR."""
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QLabel,
                               QLineEdit, QSlider, QSpinBox, QWidget)

from companion import Companion
from canvas_resize import ResizeDialog
from localization import LANGUAGES, initialize
from pet_library import PetLibrary
from state_assignments import AssignmentDialog
from studio import Studio, STYLE


def settle():
    for _ in range(3):
        QApplication.processEvents()


def show(window):
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    settle()


def check_controls(container, context):
    controls = (QAbstractButton, QComboBox, QLabel, QLineEdit, QSpinBox, QSlider)
    groups = {}
    for child in container.findChildren(QWidget):
        if isinstance(child, controls) and child.isVisibleTo(container):
            groups.setdefault(child.parentWidget(), []).append(child)
    for parent, children in groups.items():
        for a, b in combinations(children, 2):
            overlap = a.geometry().intersected(b.geometry())
            assert min(overlap.width(), overlap.height()) <= 1, (
                context, parent.objectName(), a.accessibleName(), a.geometry(),
                b.accessibleName(), b.geometry())


def exercise_editor(window):
    show(window)
    rig = window.mode == "Skeletal"
    window.create_action("Animation " + "長い名前 " * 12, "Wake up")
    if rig:
        window.select_subject("Right arm")
        window.painter.setAttribute(Qt.WA_DontShowOnScreen)
        window.open_painter()
        window.painter.resize(800, 520)
        settle()
        check_controls(window.painter, "component paint")
        window.painter.close()
    else:
        window.frame_hold.setValue(window.frame_hold.maximum())
    window.path = Path("Long project " * 12 + ".deskpet")
    window.update_document_title()
    for code in LANGUAGES:
        initialize(code)
        if rig:
            for name in ("Body", "Head", "Hair", "Right arm", "Left leg"):
                window.select_subject(name)
                settle()
                assert not window.inspector.horizontalScrollBar().maximum(), (name, code)
                dialog = ResizeDialog(window)
                dialog.advanced.setChecked(True)
                dialog.h.setValue(dialog.h.value()+12)
                show(dialog)
                assert dialog.width() <= 600 and dialog.height() <= 480, (name, code, dialog.size())
                check_controls(dialog, (name, code, "resize"))
                assert dialog.apply.isEnabled()
                dialog.posed.click()
                settle()
                assert not dialog.image.isNull()
                dialog.reject()
                dialog.deleteLater()
            window.select_subject("Right arm")
        dialog = AssignmentDialog(window)
        show(dialog)
        assert dialog.width() <= 500, (code, dialog.width())
        assert dialog.rules() == window.p.rules
        check_controls(dialog, (code, "state assignments"))
        dialog.close()
        dialog.deleteLater()
        for area in (Qt.BottomDockWidgetArea, Qt.RightDockWidgetArea,
                     Qt.LeftDockWidgetArea, Qt.TopDockWidgetArea):
            window.addDockWidget(area, window.timeline_dock)
            for w, h in ((800, 540), (900, 600), (1366, 768), (1920, 1080)):
                window.resize(w, h)
                settle()
                context = window.mode, code, area, w, h
                assert window.width() <= w and window.height() <= h, (context, window.geometry())
                assert min(window.canvas.width(), window.canvas.height()) >= 260, context
                assert window.play_button.isVisible(), context
                assert not window.timeline_scroll.horizontalScrollBar().maximum(), context
                assert window.motion.currentData() == window.action, context
                check_controls(window.timeline_dock, context)
                if rig:
                    assert not window.inspector.horizontalScrollBar().maximum(), context
                    check_controls(window.inspector, context)
                else:
                    assert window.timeline.viewport().width() >= window.timeline.gridSize().width(), context
    window.reset_layout()
    window.resize(900, 600)
    initialize("en")
    settle()
    if rig:
        assert not window.subjects.verticalScrollBar().maximum()
        slider = window.scrubber
        QTest.mouseClick(slider, Qt.LeftButton, pos=QPoint(slider.width() // 2, slider.height() // 2))
        assert abs(slider.value() - slider.maximum() / 2) <= 1
        QTest.mousePress(slider, Qt.LeftButton, pos=QPoint(1, slider.height() // 2))
        assert slider.value() == 0
        QTest.mouseMove(slider, QPoint(slider.width() - 1, slider.height() // 2))
        assert slider.value() == slider.maximum()
        QTest.mouseRelease(slider, Qt.LeftButton, pos=QPoint(slider.width() // 2, slider.height() // 2))
        assert not slider.isSliderDown() and abs(slider.value() - slider.maximum() / 2) <= 1
        assert slider.keys == sorted(window.p.clips[window.action])
    else:
        assert window.timeline.viewport().width() >= 4 * window.timeline.gridSize().width()
    position = lambda: window.scrubber.value() if rig else window.frame
    before = position()
    window.step_frame(1)
    assert position() == before + 1
    window.step_frame(-1)
    assert position() == before
    window.history.setClean()
    window.close()
    window.deleteLater()
    settle()


def test_editor_layouts():
    app = QApplication.instance() or QApplication([])
    if app.platformName() == "offscreen":
        # Windows' offscreen plugin can otherwise report square glyphs for every letter.
        for font in ("segoeui.ttf", "seguisb.ttf", "msyh.ttc", "msjh.ttc", "YuGothM.ttc"):
            path = Path("C:/Windows/Fonts") / font
            if path.exists():
                QFontDatabase.addApplicationFont(str(path))
    with TemporaryDirectory() as tmp, patch("studio.PaintEngine", return_value=None):
        settings = QSettings(str(Path(tmp) / "layout.ini"), QSettings.IniFormat)
        for mode in ("Skeletal", "2D"):
            exercise_editor(Studio(mode, settings))
        with patch("pet_library.library_folder", return_value=Path(tmp)), patch("pet_library.recovery_files", return_value=[]):
            library = PetLibrary(STYLE)
        companion = Companion(library, settings)
        companion.tabs.setCurrentWidget(companion.settings_page)
        for window in (library, companion):
            show(window)
            for code in LANGUAGES:
                initialize(code)
                window.resize(480, 380)
                settle()
                assert window.width() <= 480 and window.height() <= 380
                if window is companion:
                    assert not companion.settings_page.horizontalScrollBar().maximum()
                check_controls(window, (type(window).__name__, code))
            window.close()
    print("160 editor layouts plus launcher and companion passed at", library.devicePixelRatioF())


if __name__ == "__main__":
    test_editor_layouts()
