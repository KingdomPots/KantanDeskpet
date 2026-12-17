"""Measure editor processing time, excluding device input and display latency."""
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from studio import Studio


def measure(app, mode, folder):
    settings = QSettings(str(folder / f"{mode}.ini"), QSettings.IniFormat)
    editor = Studio(mode, settings)
    editor.show()
    if mode == "Skeletal":
        editor.open_painter()
    app.processEvents()

    def timed(operation, *args):
        start = perf_counter()
        operation(*args)
        app.processEvents()
        return (perf_counter() - start) * 1000

    starts, moves, ends = [], [], []
    for stroke in range(12):
        starts.append(timed(editor.press, 10, 10 + stroke))
        for step in range(12):
            editor.queue_point(12 + 4 * step, 10 + stroke + 3 * step)
            # Force the batch now so timer scheduling isn't counted as rendering.
            moves.append(timed(editor.flush_points))
        ends.append(timed(editor.release, 60, 48 + stroke))
    print(f"{mode} median ms   press {median(starts):.2f}   "
          f"move batch {median(moves):.2f}   release {median(ends):.2f}")
    editor.history.setClean()
    editor.close()
    app.processEvents()


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    application = QApplication(["Deskpet drawing benchmark"])
    with TemporaryDirectory() as directory:
        for kind in ("2D", "Skeletal"):
            measure(application, kind, Path(directory))
