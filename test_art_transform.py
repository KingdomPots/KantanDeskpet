"""Pixel and interaction tests for the paint transform preview."""

import os

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from art_transform import Transform


def drawing():
    base = Image.new("RGBA", (26, 20))
    base.paste((197, 56, 12, 139), (8, 4, 16, 14))
    base.putpixel((8, 5), (98, 44, 88, 255))
    return base


def test_transform_identity_and_cancellation():
    image = drawing()
    original = image.tobytes()
    t = Transform(image)
    for smooth in (False, True):
        t.smooth = smooth
        t.edit(2, 25)
        t.render()
        t.edit(2, 100)
        assert t.render().tobytes() == original
    t.nudge(0.5, 0.5)
    assert t.center == t.origin + complex(0.5, 0.5)
    t.reset()
    t.rotate(90)
    t.rotate(-90)
    assert t.render().tobytes() == original
    assert image.tobytes() == original


def test_selection_and_duplicate():
    base = drawing()
    mask = Image.new("L", base.size)
    mask.paste(255, (8, 4, 10, 6))
    for duplicate in (False, True):
        t = Transform(base, mask, duplicate=duplicate)
        t.nudge(10, 3)
        result = t.render()
        assert t.transformed_mask().getbbox() == (18, 7, 20, 9)
        assert result.getpixel((18, 8)) == base.getpixel((8, 5))
        assert bool(result.getpixel((8, 5))[3]) == duplicate
        assert result.getpixel((11, 5)) == base.getpixel((11, 5))


def test_incoming_and_clipping():
    t = Transform(drawing(), incoming=Image.new("RGBA", (4, 4), "blue"))
    assert t.transformed_mask().getbbox() == (11, 8, 15, 12)
    t.nudge(-11, 0)
    assert not t.clipped()
    t.nudge(-1, 0)
    assert t.clipped()
    t = Transform(drawing(), incoming=drawing())
    t.nudge(-8, 0)
    assert not t.clipped()
    t.nudge(-1, 0)
    assert t.clipped()


def test_resize_drag():
    t = Transform(drawing())
    t.press(16, 14, 10)
    t.move(24, 24)
    t.release()
    assert t.width == 16 and t.height == 20
    assert t.handles()[-1, -1] == complex(8, 4)
    t.reset()
    t.press(16, 9, 10)
    t.move(18, 9, Qt.AltModifier)
    assert t.width == 12 and t.height == 10
    assert t.center == t.origin
    t.release()
    t.press(8, 6, 10)
    t.move(11, 13, Qt.ShiftModifier)
    assert t.center == t.origin + 7j


def test_pivot_and_flip():
    t = Transform(drawing())
    t.press(12, 9, 10)
    t.move(8, 4)
    t.release()
    t.rotate(90)
    assert abs(t.center - complex(3, 8)) < 1e-6
    t.reset()
    t.smooth = False
    t.command(0)
    assert t.render().getpixel((15, 5)) == drawing().getpixel((8, 5))
    t.command(1)
    assert t.render().getpixel((15, 12)) == drawing().getpixel((8, 5))


def test_empty():
    with pytest.raises(ValueError):
        Transform(Image.new("RGBA", (8, 8)))
    with pytest.raises(ValueError):
        Transform(drawing(), Image.new("L", (26, 20)))


def test_toolbar():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    t = Transform(drawing())
    events = []
    bar = t.toolbar(parent, lambda: events.append(True), lambda: None, lambda: None)
    bar.show()
    app.processEvents()
    assert bar.sizeHint().width() <= 800
    assert bar.sizeHint().height() <= 38
    t.fields[2].setValue(200)
    assert t.width == 16 and t.height == 20
    assert events == [True]
