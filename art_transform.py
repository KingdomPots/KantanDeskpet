"""Non-destructive artwork transforms in canvas coordinates, independent of the rig."""

from cmath import phase, rect
from math import degrees, radians

from PIL import Image, ImageChops
from PySide6.QtCore import QPointF, QSettings, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPen, QPolygonF
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QMenu, QToolButton, QWidget

from app_metadata import PRODUCER, PRODUCT
from component_inspector import PropertyLabel
from localization import bind, tr


class Transform:
    """A point is represented as x + y*j. Positive rotation is clockwise on screen."""

    def __init__(self, base, mask=None, incoming=None, *, duplicate=False):
        self.base = base.copy()
        if incoming is not None:
            self.source = incoming.convert("RGBA")
            self.mask = self.source.getchannel("A").point(lambda a: 255 if a else 0)
            x = (base.width - self.source.width) // 2
            y = (base.height - self.source.height) // 2
        else:
            alpha = base.getchannel("A")
            if mask is None:
                mask = alpha.point(lambda a: 255 if a else 0)
            bounds = mask.getbbox()
            if not bounds:
                raise ValueError("empty mask")
            x, y = bounds[:2]
            self.mask = mask.crop(bounds)
            self.source = base.crop(bounds)
            self.source.putalpha(
                ImageChops.multiply(self.source.getchannel("A"), self.mask)
            )
            if not duplicate:
                self.base.paste((0, 0, 0, 0), (0, 0, *base.size), mask)
        if not self.source.getbbox():
            raise ValueError("empty artwork")
        self.origin = complex(x, y) + complex(*self.source.size) / 2
        self.fields = []
        self.changed = lambda: None
        self.drag = None
        self.smooth = QSettings(PRODUCER, PRODUCT).value(
            "paint/smooth", False, type=bool
        )
        self.reset()

    def reset(self):
        self.center = self.pivot = self.origin
        self.width, self.height = self.source.size
        self.angle = 0
        self.flip_x = self.flip_y = 1
        self.sync()

    @property
    def rotation(self):
        return rect(1, radians(self.angle))

    def matrix(self):
        # Inverse mapping for Pillow. Work on the original pixels at every zoom.
        r = self.rotation
        sx = self.flip_x * self.source.width / self.width
        sy = self.flip_y * self.source.height / self.height
        offset = self.center / r
        return (
            sx * r.real,
            sx * r.imag,
            self.source.width / 2 - sx * offset.real,
            -sy * r.imag,
            sy * r.real,
            self.source.height / 2 - sy * offset.imag,
        )

    def render(self):
        key = self.matrix(), self.smooth
        if key != getattr(self, "_key", None):
            # Pillow premultiplies before filtering. Avoid rounding semi-transparent
            # pixels when no interpolation is needed (including quarter turns).
            exact = (self.width, self.height) == self.source.size and all(
                abs(v - round(v)) < 1e-9 for v in key[0]
            )
            sample = (
                Image.Resampling.BICUBIC
                if self.smooth and not exact
                else Image.Resampling.NEAREST
            )
            layer = self.source.transform(
                self.base.size, Image.Transform.AFFINE, key[0], sample
            )
            self.preview = Image.alpha_composite(self.base, layer)
            self._key = key
        return self.preview

    def transformed_mask(self):
        return self.mask.transform(
            self.base.size, Image.Transform.AFFINE, self.matrix()
        )

    def clipped(self):
        w, h = self.base.size
        sw, sh = self.source.size
        r = self.rotation

        def outside(x, y):
            p = self.center + r * complex(
                (x / sw - 0.5) * self.width * self.flip_x,
                (y / sh - 0.5) * self.height * self.flip_y,
            )
            return not (-1e-7 <= p.real <= w + 1e-7 and -1e-7 <= p.imag <= h + 1e-7)

        if not any(outside(x, y) for x in (0, sw) for y in (0, sh)):
            return False
        # A rotated transparent margin may cross the canvas without losing art.
        a = self.source.getchannel("A")
        for y in range(sh):
            b = a.crop((0, y, sw, y + 1)).getbbox()
            if b and any(outside(i, j) for i in (b[0], b[2]) for j in (y, y + 1)):
                return True
        return False

    def handles(self):
        return {
            (i, j): self.center
            + self.rotation * complex(i * self.width, j * self.height) / 2
            for i in (-1, 0, 1)
            for j in (-1, 0, 1)
            if i or j
        }

    def draw(self, painter, scale):
        def point(z):
            return QPointF(z.real * scale, z.imag * scale)

        painter.save()
        handles = self.handles()
        poly = QPolygonF(
            [point(handles[k]) for k in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        )
        painter.setBrush(Qt.NoBrush)
        top = handles[0, -1]
        knob = top - self.rotation * 21j / scale
        for colour, size in (("#122c37", 3), ("#acffec", 1)):
            painter.setPen(QPen(QColor(colour), size))
            painter.drawPolygon(poly)
            painter.drawLine(point(top), point(knob))
        painter.setPen(QPen(QColor("#122c37"), 1))
        painter.setBrush(QColor("white"))
        for z in handles.values():
            p = point(z)
            painter.drawRect(round(p.x()) - 3, round(p.y()) - 3, 6, 6)
        painter.drawEllipse(point(knob), 4, 4)
        painter.setBrush(QColor("#83e0cb"))
        painter.drawEllipse(point(self.pivot), 5, 5)
        painter.drawEllipse(point(self.pivot), 1, 1)
        painter.restore()

    def contains(self, x, y):
        d = (complex(x, y) - self.center) / self.rotation
        return abs(d.real) <= self.width / 2 and abs(d.imag) <= self.height / 2

    def press(self, x, y, scale, modifiers=Qt.NoModifier):
        p = complex(x, y)
        handles = self.handles()
        handles["pivot"] = self.pivot
        kind = min(handles, key=lambda k: abs(handles[k] - p))
        if abs(handles[kind] - p) * scale > 6:
            kind = "move" if self.contains(x, y) else "rotate"
        self.drag = (
            kind,
            p,
            self.center,
            self.pivot,
            self.width,
            self.height,
            self.angle,
        )

    def move(self, x, y, modifiers=Qt.NoModifier):
        if not self.drag:
            return
        kind, start, c, pivot, w, h, angle = self.drag
        p = complex(x, y)
        shift = bool(modifiers & Qt.ShiftModifier)
        d = p - start
        if kind == "pivot":
            self.pivot = pivot + d
        elif kind == "move":
            if shift:
                d = d.real if abs(d.real) > abs(d.imag) else d.imag * 1j
            d = complex(round(d.real), round(d.imag))
            self.center, self.pivot = c + d, pivot + d
        elif kind == "rotate":
            delta = degrees(phase(p - pivot) - phase(start - pivot))
            self.angle = angle + delta
            if shift:
                self.angle = 15 * round(self.angle / 15)
            self.center = pivot + (c - pivot) * rect(1, radians(self.angle - angle))
            self.angle = (self.angle + 180) % 360 - 180
        else:
            i, j = kind
            centered = bool(modifiers & Qt.AltModifier)
            delta = d / self.rotation * (2 if centered else 1)
            nw, nh = w + i * delta.real, h + j * delta.imag
            if i and j and (self.locked != shift):
                factor = max(1 / max(w, h), (w * nw + h * nh) / (w * w + h * h))
                nw, nh = w * factor, h * factor
            self.width = min(self.source.width * 100, max(1, round(nw)))
            self.height = min(self.source.height * 100, max(1, round(nh)))
            offset = complex(i * (self.width - w), j * (self.height - h)) / 2
            self.center = c if centered else c + self.rotation * offset
            self.pivot = pivot + self.center - c
        self.sync()

    locked = True

    def release(self):
        self.drag = None

    def nudge(self, dx, dy):
        self.center += complex(dx, dy)
        self.pivot += complex(dx, dy)
        self.sync()

    def rotate(self, delta):
        self.angle = (self.angle + delta + 180) % 360 - 180
        self.center = self.pivot + (self.center - self.pivot) * rect(1, radians(delta))
        self.sync()

    def command(self, index):
        if index == 0:
            self.flip_x *= -1
        elif index == 1:
            self.flip_y *= -1
        elif index == 5:
            self.reset()
        else:
            self.rotate((90, -90, 180)[index - 2])
        self.changed()

    commands = (
        "Flip horizontally",
        "Flip vertically",
        "Rotate 90° clockwise",
        "Rotate 90° counterclockwise",
        "Rotate 180°",
        "Reset transform",
    )

    def context_menu(self, parent, global_pos):
        menu = QMenu(parent)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        for i, title in enumerate(self.commands):
            menu.addAction(tr(title), lambda checked=False, n=i: self.command(n))
        menu.popup(global_pos)

    def sync(self):
        values = (
            self.center.real - self.width / 2,
            self.center.imag - self.height / 2,
            self.width * 100 / self.source.width,
            self.height * 100 / self.source.height,
            self.angle,
        )
        for field, value in zip(self.fields, values):
            with QSignalBlocker(field):
                field.setValue(value)

    def edit(self, index, value):
        if index == 0:
            self.nudge(value + self.width / 2 - self.center.real, 0)
        elif index == 1:
            self.nudge(0, value + self.height / 2 - self.center.imag)
        elif index == 4:
            self.rotate(value - self.angle)
        else:
            old = self.width if index == 2 else self.height
            factor = max(1, self.source.size[index - 2] * value / 100) / old
            if self.locked or index == 2:
                self.width = max(1, min(self.width * factor, self.source.width * 100))
            if self.locked or index == 3:
                self.height = max(
                    1, min(self.height * factor, self.source.height * 100)
                )
            self.sync()
        self.changed()

    def toolbar(self, parent, changed, apply, cancel):
        self.changed = changed
        bar = QWidget(parent)
        row = QHBoxLayout(bar)
        row.setContentsMargins(2, 0, 2, 0)
        row.setSpacing(3)

        def glyph(symbol, title, callback):
            b = QToolButton()
            b.setText(symbol)
            b.setFixedSize(28, 28)
            b.setFocusPolicy(Qt.StrongFocus)
            bind(b, "setToolTip", title)
            bind(b, "setAccessibleName", title)
            b.clicked.connect(lambda checked=False: callback())
            row.addWidget(b)
            return b

        titles = (
            "Horizontal position",
            "Vertical position",
            "Width",
            "Height",
            "Angle",
        )
        for i, title in enumerate(titles):
            field = QDoubleSpinBox()
            field.setButtonSymbols(QDoubleSpinBox.NoButtons)
            field.setRange(
                0.01 if i in (2, 3) else -99999, 10000 if i in (2, 3) else 99999
            )
            field.setDecimals(2 if i in (2, 3) else 1)
            field.setKeyboardTracking(False)
            field.setFixedWidth(76)
            field.setSuffix(("", "", "%", "%", "°")[i])
            bind(field, "setAccessibleName", title)
            bind(field, "setToolTip", title)
            field.valueChanged.connect(lambda v, n=i: self.edit(n, v))
            self.fields.append(field)
            label = PropertyLabel(None, field, "XYWH∠"[i])
            row.addWidget(label)
            row.addWidget(field)
            if i == 2:
                lock = glyph(
                    "∞",
                    "Lock aspect ratio",
                    lambda: setattr(self, "locked", not self.locked),
                )
                lock.setCheckable(True)
                lock.setChecked(True)
        for i, symbol in enumerate(("↔", "↕")):
            glyph(symbol, self.commands[i], lambda n=i: self.command(n))
        glyph("↺", self.commands[5], self.reset_and_update)
        interpolation = glyph("▦", "Interpolation", lambda: None)
        menu = QMenu(interpolation)
        interpolation.setMenu(menu)
        interpolation.setPopupMode(QToolButton.InstantPopup)

        def choose(smooth):
            self.smooth = smooth
            QSettings(PRODUCER, PRODUCT).setValue("paint/smooth", smooth)
            for i, a in enumerate(menu.actions()):
                a.setChecked(i == smooth)
            self.changed()

        for i, title in enumerate(("Nearest neighbour", "Smooth")):
            action = menu.addAction(
                tr(title), lambda checked=False, n=i: choose(bool(n))
            )
            bind(action, "setText", title)
            action.setCheckable(True)
            action.setChecked(i == self.smooth)
        glyph("✓", "Apply", apply)
        glyph("✕", "Cancel", cancel)
        self.sync()
        return bar

    def reset_and_update(self):
        self.command(5)
