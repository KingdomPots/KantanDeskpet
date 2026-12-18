"""Exercise both paint surfaces with Qt events and temporary project data."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image
from PySide6.QtCore import Qt, QSettings, QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog
from art_export import ExportDialog
from studio import Studio


def exercise(app, folder, mode, cycles):
    editor = Studio(mode, QSettings(str(folder / (mode + ".ini")), QSettings.IniFormat))
    editor.show()
    if mode == "Skeletal":
        editor.open_painter()
    a = editor.artwork
    canvas = a.canvas
    a.owner.activateWindow()
    canvas.setFocus()
    app.processEvents()

    def key(code, modifiers=Qt.NoModifier):
        QTest.keyClick(canvas, code, modifiers)
        app.processEvents()

    def drag(*points):
        rect = canvas.sheet()
        pts = [
            (
                rect.topLeft() + QPointF(x, y) * rect.width() / editor.art().width
            ).toPoint()
            for x, y in points
        ]
        QTest.mousePress(canvas, Qt.LeftButton, pos=pts[0])
        for point in pts[1:]:
            QTest.mouseMove(canvas, point)
        QTest.mouseRelease(canvas, Qt.LeftButton, pos=pts[-1])
        app.processEvents()

    ctrl = Qt.ControlModifier
    key(Qt.Key_M)
    assert editor.tool == "Rectangular marquee"
    drag((3, 3), (18, 18))
    assert a.mask and a.mask.getpixel((10, 10))
    key(Qt.Key_G)
    editor.set_colour("#ed12fe")
    editor.press(5, 5)
    assert editor.art().getpixel((5, 5)) == (237, 18, 254, 255)
    assert editor.art().getpixel((1, 1)) != (237, 18, 254, 255)
    key(Qt.Key_L)
    assert editor.tool == "Lasso"
    drag((2, 2), (19, 2), (19, 19), (2, 19), (2, 2))
    assert a.mask and a.mask.getpixel((5, 5))
    original = editor.art().tobytes()
    for _ in range(cycles):
        old_bounds = a.mask.getbbox()
        key(Qt.Key_T, ctrl)
        assert a.transform
        key(Qt.Key_Right)
        key(Qt.Key_Escape)
        assert not a.transform and a.mask and editor.art().tobytes() == original
        key(Qt.Key_T, ctrl)
        key(Qt.Key_Right)
        key(Qt.Key_Return)
        assert not a.transform and editor.art().tobytes() != original
        key(Qt.Key_Z, ctrl)
        assert editor.art().tobytes() == original
        assert a.mask.getbbox() == old_bounds
        key(Qt.Key_Y, ctrl)
        assert editor.art().tobytes() != original
        key(Qt.Key_Z, ctrl)
        key(Qt.Key_M)
        drag((2, 2), (19, 19))
    key(Qt.Key_V)
    assert editor.tool == "Move"
    drag((5, 5), (8, 7))
    assert editor.art().tobytes() != original
    key(Qt.Key_C, ctrl)
    key(Qt.Key_V, ctrl)
    assert a.transform and a.incoming
    key(Qt.Key_Escape)
    moved = editor.art().tobytes()
    key(Qt.Key_X, ctrl)
    assert editor.art().tobytes() != moved
    key(Qt.Key_Z, ctrl)
    assert editor.art().tobytes() == moved
    key(Qt.Key_C, ctrl | Qt.ShiftModifier)
    key(Qt.Key_Delete)
    assert editor.art().tobytes() != moved
    key(Qt.Key_Z, ctrl)
    assert editor.art().tobytes() == moved
    mask = a.mask.copy()
    key(Qt.Key_I, ctrl | Qt.ShiftModifier)
    assert a.mask.getpixel((0, 0)) == 255
    key(Qt.Key_I, ctrl | Qt.ShiftModifier)
    assert a.mask.tobytes() == mask.tobytes()
    key(Qt.Key_D, ctrl)
    assert a.mask is None
    key(Qt.Key_A, ctrl)
    assert a.mask.getbbox() == (0, 0, *editor.art().size)
    if mode == "Skeletal":
        n = len(editor.p.parts[editor.part])
        key(Qt.Key_J, ctrl)
        assert len(editor.p.parts[editor.part]) == n + 1
        key(Qt.Key_Z, ctrl)
        assert len(editor.p.parts[editor.part]) == n
    key(Qt.Key_E, ctrl | Qt.ShiftModifier)
    dialog = app.activeModalWidget()
    assert isinstance(dialog, ExportDialog)
    dest = folder / (mode + ".png")
    dialog.scale.setCurrentIndex(1)
    before = editor.history.index()
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(dest), "")):
        dialog.save_button.click()
    app.processEvents()
    with Image.open(dest) as png:
        assert png.mode == "RGBA" and png.size == tuple(
            n * 2 for n in editor.art().size
        )
    assert editor.history.index() == before
    a.owner.activateWindow()
    canvas.setFocus()
    app.processEvents()
    key(Qt.Key_T, ctrl)
    assert a.transform
    if mode == "Skeletal":
        editor.select_subject("Right arm")
    else:
        editor.add_frame(True)
    assert a.transform is None and a.mask is None
    if app.platformName() == "offscreen":
        app.clipboard().clear()
    editor.history.setClean()
    editor.close()
    app.processEvents()
    print(
        mode,
        cycles,
        "transform cycles, selection, move, clipboard, PNG passed",
        flush=True,
    )


def test_drawing_tools(qapp, tmp_path):
    for mode in ("2D", "Skeletal"):
        exercise(qapp, tmp_path, mode, 12)


if __name__ == "__main__":
    app = QApplication(["Deskpet drawing tests"])
    with TemporaryDirectory() as folder:
        test_drawing_tools(app, Path(folder))
