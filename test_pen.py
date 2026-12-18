"""Send actual Qt tablet events through both Deskpet drawing surfaces."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from statistics import median, quantiles
from time import perf_counter, sleep

from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
from PySide6.QtGui import QInputDevice, QPointingDevice, QTabletEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from studio import Studio


class Tablet:
    def __init__(self, canvas):
        self.canvas = canvas
        self.pen, self.rubber = [
            QPointingDevice(
                "Test stylus",
                i,
                QInputDevice.DeviceType.Stylus,
                tip,
                QInputDevice.Capability.Position | QInputDevice.Capability.Pressure,
                1,
                2,
            )
            for i, tip in enumerate(
                (QPointingDevice.PointerType.Pen, QPointingDevice.PointerType.Eraser),
                100,
            )
        ]

    def send(self, kind, x, y, pressure, invert=False):
        sheet = self.canvas.sheet()
        w, h = self.canvas.s.art().size
        pos = sheet.topLeft() + QPointF(x * sheet.width() / w, y * sheet.height() / h)
        button = Qt.NoButton if kind == QEvent.TabletMove else Qt.LeftButton
        buttons = (
            Qt.LeftButton
            if kind == QEvent.TabletPress
            or (kind == QEvent.TabletMove and self.canvas.pen_down)
            else Qt.NoButton
        )
        event = QTabletEvent(
            kind,
            self.rubber if invert else self.pen,
            pos,
            pos,
            pressure,
            0,
            0,
            0,
            0,
            0,
            Qt.NoModifier,
            button,
            buttons,
        )
        QApplication.sendEvent(self.canvas, event)
        assert event.isAccepted()

    def stroke(self, points, invert=False):
        self.send(QEvent.TabletPress, *points[0], invert)
        for sample in points[1:]:
            self.send(QEvent.TabletMove, *sample, invert)
        self.send(QEvent.TabletRelease, *points[-1][:2], 0, invert)
        assert not self.canvas.pen_down and not self.canvas.s.dragging


def exercise(app, folder, mode):
    s = Studio(mode, QSettings(str(folder / (mode + ".ini")), QSettings.IniFormat))
    s.show()
    if mode == "Skeletal":
        s.open_painter()
    app.processEvents()
    a = s.artwork
    a.owner.activateWindow()
    a.canvas.setFocus()
    app.processEvents()
    pen = Tablet(a.canvas)
    s.size.setValue(16)
    s.hardness.setValue(100)
    s.set_colour("#cc3399")
    for tool, inverted in [
        ("Brush", False),
        ("Eraser", False),
        ("Brush", True),
        ("Pencil", False),
    ]:
        erase = inverted or tool == "Eraser"
        s.set_tool(tool)
        s.art().paste(
            (20, 30, 40, 255) if erase else (0, 0, 0, 0), (0, 0, *s.art().size)
        )
        before = s.art().tobytes()
        pen.stroke([(10, 24, 0.05), (35, 24, 0.5), (62, 24, 1)], inverted)
        widths = [
            sum((s.art().getpixel((x, y))[3] < 128) == erase for y in range(48))
            for x in (11, 34, 58)
        ]
        if tool == "Pencil":
            assert widths == [16] * 3, widths
        else:
            assert widths[0] < widths[1] < widths[2] and widths[2] >= 13, widths
        print(mode, tool, "inverted" if inverted else "", widths)
        assert s.tool == tool
        s.undo_edit()
        assert s.art().tobytes() == before

    s.set_tool("Brush")
    pen.stroke([(28, 28, 0.05), (28, 28, 1)])
    assert s.art().getpixel((34, 28))[3] > 128
    s.undo_edit()
    pen.stroke([(28, 28, 0.05)])
    assert s.art().getpixel((34, 28))[3] == 0
    s.undo_edit()
    pen.stroke([(20, 20, 1), (35, 20, 1)])
    original = s.art().tobytes()
    for tool in ("Rectangular marquee", "Lasso"):
        s.set_tool(tool)
        pen.stroke(
            [(8, 8, 0.2), (48, 8, 1), (48, 35, 0.6), (8, 35, 0.5), (8, 8, 0.1)]
            if tool == "Lasso"
            else [(8, 8, 0.1), (48, 35, 0.9)]
        )
        assert a.mask and a.mask.getpixel((22, 20)) and not a.mask.getpixel((2, 2))
        s.set_tool("Move")
        pen.stroke([(22, 20, 0.1), (28, 23, 1)])
        assert s.art().tobytes() != original and a.mask.getpixel((50, 20))
        s.undo_edit()
        assert s.art().tobytes() == original
        QTest.keyClick(a.canvas, Qt.Key_T, Qt.ControlModifier)
        app.processEvents()
        t = a.transform
        assert t
        corner = t.handles()[1, 1]
        pen.stroke(
            [(corner.real, corner.imag, 0.1), (corner.real + 5, corner.imag + 4, 1)]
        )
        assert t.width > 40
        pen.send(QEvent.TabletMove, 2, 2, 0)
        assert not t.drag
        QTest.keyClick(a.canvas, Qt.Key_Return)
        assert not a.transform and s.art().tobytes() != original
        s.undo_edit()
        assert s.art().tobytes() == original
        QTest.keyClick(a.canvas, Qt.Key_T, Qt.ControlModifier)
        app.processEvents()
        pen.stroke([(60, 22, 0.1), (28, 53, 1)])
        assert 75 < abs(a.transform.angle) < 105
        QTest.keyClick(a.canvas, Qt.Key_Escape)
        assert not a.transform and s.art().tobytes() == original
        a.select(None)

    s.set_tool("Brush")
    timings = []
    for i in range(15):
        pen.send(QEvent.TabletPress, 9, 30, 0.2)
        for k in range(12):
            start = perf_counter()
            for j in range(4):
                pen.send(
                    QEvent.TabletMove, 10 + 4 * k + j, 30 + i % 5, (k * 4 + j) / 48
                )
            s.flush_points()
            app.processEvents()
            timings.append(1000 * (perf_counter() - start))
        pen.send(QEvent.TabletRelease, 57, 30 + i % 5, 0)
        app.processEvents()
    print(
        f"{mode} tablet tests passed, 4-sample batch median {median(timings):.2f} ms, "
        f"p95 {quantiles(timings, n=100)[94]:.2f} ms"
    )
    # Pace a second stream through the actual timer rather than forcing flushes.
    # Record each sample up to the point its batch has updated the editor pixels.
    latencies = []
    pending = []
    original_apply = s.apply_points

    def observe(points, **kwargs):
        original_apply(points, **kwargs)
        now = perf_counter()
        latencies.extend((now - t) * 1000 for t in pending[: len(points)])
        del pending[: len(points)]

    s.apply_points = observe
    pen.send(QEvent.TabletPress, 10, 30, 0.3)
    start = perf_counter()
    for i in range(240):
        due = start + i / 240
        while perf_counter() < due:
            app.processEvents()
            sleep(0.0002)
        pending.append(perf_counter())
        pen.send(
            QEvent.TabletMove,
            10 + abs(48 - i % 96),
            30 + i // 48,
            0.2 + 0.8 * (i % 40) / 40,
        )
        app.processEvents()
    pen.send(QEvent.TabletRelease, 11, 34, 0)
    elapsed = perf_counter() - start
    assert len(latencies) == 240 and not pending and not s.pending_points
    print(
        f"{mode} 240 events in {elapsed:.3f}s, dispatch to pixel update "
        f"median {median(latencies):.2f} ms, p95 {quantiles(latencies, n=100)[94]:.2f} ms"
    )
    s.apply_points = original_apply
    s.history.setClean()
    s.close()
    app.processEvents()


def test_tablet_input(qapp, tmp_path):
    for name in ("2D", "Skeletal"):
        exercise(qapp, tmp_path, name)


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    application = QApplication(["Deskpet tablet tests"])
    with TemporaryDirectory() as root:
        test_tablet_input(application, Path(root))
