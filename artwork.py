"""Selection and transient artwork edits for the frame and component canvases."""

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageOps
from PIL.ImageQt import ImageQt, fromqimage
from PySide6.QtCore import QObject, Qt, QEvent, QTimer, QPointF
from PySide6.QtGui import QPainterPath, QPen, QColor, QGuiApplication, QPolygonF
from PySide6.QtWidgets import QComboBox, QMessageBox, QToolBar, QCheckBox
from art_export import ExportDialog
from art_transform import Transform
from localization import tr, bind
from deskpet import PaintLayer, MAX_LAYER_PIXELS

SELECT = ("Rectangular marquee", "Lasso")


def outline(mask):
    # Trace horizontal and vertical runs once per change, not every animation tick.
    path = QPainterPath()
    data = np.pad(np.asarray(mask) != 0, 1)
    for transpose, a in enumerate((data, data.T)):
        edges = a[1:] != a[:-1]
        rows, cols = np.nonzero(edges[:, 1:] != edges[:, :-1])
        for i in range(0, len(rows), 2):
            y, x, end = int(rows[i]), int(cols[i]), int(cols[i + 1])
            path.moveTo(y, x) if transpose else path.moveTo(x, y)
            path.lineTo(y, end) if transpose else path.lineTo(end, y)
    return path


def isolate(image, mask):
    if mask is None:
        return image.copy()
    return Image.composite(image, Image.new("RGBA", image.size), mask)


class Artwork(QObject):
    def __init__(self, s, owner, layout):
        super().__init__(owner)
        self.s, self.owner, self.canvas = s, owner, owner.canvas
        self.flat = s.mode == "2D"
        self.mask = self.transform = self.preview = self.drag = self.target = None
        self.bar = None
        self.points = []
        self.phase = 0
        self.timer = QTimer(self)
        self.timer.setInterval(140)
        self.timer.timeout.connect(self.animate)
        self.mode = QComboBox()
        self.mode.addItems(["", "", ""])

        def translate_modes():
            for i, name in enumerate(("Replace", "Add", "Subtract")):
                self.mode.setItemText(i, tr(name))

        translate_modes()
        from localization import on_language_change

        on_language_change(self.mode, translate_modes)
        bind(self.mode, "setAccessibleName", "Selection mode")
        layout.addWidget(self.mode)
        self.snap = bind(QCheckBox(), "setText", "Pixel snapping")
        self.snap.setChecked(True)
        layout.addWidget(self.snap)
        self.options()
        self.canvas.setFocusPolicy(Qt.StrongFocus)
        self.canvas.installEventFilter(self)
        owner.installEventFilter(self)
        self.commands = {
            "Ctrl+T": ("Free Transform", self.start),
            "Ctrl+A": (
                "Select all",
                lambda: self.select(Image.new("L", s.art().size, 255)),
            ),
            "Ctrl+D": ("Deselect", lambda: self.select(None)),
            "Ctrl+Shift+I": ("Invert selection", self.invert),
            "Ctrl+C": ("Copy", self.copy),
            "Ctrl+Shift+C": ("Copy merged", lambda: self.copy(True)),
            "Ctrl+X": ("Cut", self.cut),
            "Ctrl+V": ("Paste", self.paste),
            "Del": ("Delete", self.clear),
        }
        if not self.flat:
            self.commands["Ctrl+J"] = ("Duplicate selection to layer", self.duplicate)
        self.commands["Ctrl+Shift+E"] = ("Export art…", self.export)

    def install(self, menu):
        menu.addSeparator()
        for shortcut, (label, fn) in self.commands.items():
            action = menu.addAction(
                label, shortcut, lambda checked=False, f=fn: self.command(f)
            )
            bind(action, "setText", label)
        if not self.flat:
            self.owner.layers.viewport().installEventFilter(self)

    def command(self, fn):
        if self.transform:
            self.owner.statusBar().showMessage(
                tr("Apply the transform before continuing."), 2400
            )
            return
        self.s.stop()
        self.sync()
        fn()

    def options(self):
        self.mode.setVisible(self.s.tool in SELECT and not self.transform)
        self.snap.setVisible(self.s.tool == "Move" and not self.transform)
        self.s.brush_options.setVisible(
            self.s.tool not in (*SELECT, "Move") and not self.transform
        )

    def eventFilter(self, obj, event):
        kind = event.type()
        if (
            kind == QEvent.MouseButtonPress
            and obj is not self.canvas
            and obj is not self.owner
        ):
            if event.modifiers() & Qt.ControlModifier:
                row = self.owner.layers.indexAt(event.position().toPoint()).row()
                if row >= 0:
                    layer = self.s.p.parts[self.s.part][-1 - row]
                    self.select(
                        layer.image.getchannel("A").point(lambda a: 255 if a else 0)
                    )
                    return True
        if kind == QEvent.KeyPress and obj in (self.owner, self.canvas):
            key = event.key()
            if key == Qt.Key_Escape:
                if self.transform or self.points:
                    self.cancel()
                elif self.mask:
                    self.select(None)
                elif not self.flat:
                    self.owner.close()
                return True
            if self.transform and key in (Qt.Key_Enter, Qt.Key_Return):
                self.apply()
                return True
            dirs = {
                Qt.Key_Left: (-1, 0),
                Qt.Key_Right: (1, 0),
                Qt.Key_Up: (0, -1),
                Qt.Key_Down: (0, 1),
            }
            if (
                key in dirs
                and (self.transform or self.s.tool == "Move")
                and not event.modifiers() & Qt.ControlModifier
            ):
                direct = not self.transform
                if direct:
                    self.s.stop()
                    self.start(moving=True)
                if self.transform:
                    step = 10 if event.modifiers() & Qt.ShiftModifier else 1
                    self.transform.nudge(*(v * step for v in dirs[key]))
                    self.update()
                    if direct:
                        self.apply()
                return True
        return False

    def key(self):
        s = self.s
        return (
            (id(s.p), s.action, s.frame)
            if self.flat
            else (id(s.p), s.part, s.layer, s.art().size)
        )

    def sync(self):
        if (
            self.target != self.key()
            or self.s.playing
            or (self.transform and self.original is not self.s.art())
        ):
            self.cancel()
            self.select(None)

    def select(self, mask):
        self.target = self.key()
        self.mask = mask if mask and mask.size == self.s.art().size and mask.getbbox() else None
        if self.mask:
            self.path = outline(self.mask)
            self.timer.start()
        else:
            self.timer.stop()
        self.canvas.update()

    def animate(self):
        self.phase = (self.phase + 1) % 8
        if self.canvas.isVisible() and not self.transform:
            self.canvas.update()

    def invert(self):
        self.select(ImageOps.invert(self.mask or Image.new("L", self.s.art().size)))

    def editable(self):
        return self.flat or self.s.p.parts[self.s.part][self.s.layer].visible

    def merged(self):
        return self.s.art() if self.flat else self.s.p.component(self.s.part)

    def copy(self, merged=False):
        image = isolate(self.merged() if merged else self.s.art(), self.mask)
        if self.mask:
            image = image.crop(self.mask.getbbox())
        QGuiApplication.clipboard().setImage(ImageQt(image).copy())

    def paste(self):
        image = QGuiApplication.clipboard().image()
        if image.isNull():
            self.owner.statusBar().showMessage(
                tr("The clipboard does not contain an image."), 2400
            )
            return
        self.start(fromqimage(image).convert("RGBA"))

    def cut(self):
        if self.editable():
            self.copy()
            self.clear()

    def clear(self):
        if self.editable():
            image = self.s.art().copy()
            image.paste((0, 0, 0, 0), (0, 0, *image.size), self.mask)
            self.write(image, "Delete")

    def duplicate(self):
        s = self.s
        if not self.editable():
            return
        if s.p.layer_pixels() + s.art().width * s.art().height > MAX_LAYER_PIXELS:
            QMessageBox.warning(self.owner, tr("Add layer"), tr("Canvas is too large."))
            return
        layers = s.p.parts[s.part]
        layer = PaintLayer(layers[s.layer].name + " +", isolate(s.art(), self.mask))
        s.begin_edit("Duplicate selection to layer")
        s.layer += 1
        layers.insert(s.layer, layer)
        s.commit_edit()
        s.refresh()

    def export(self):
        sources = (
            {"Current frame": self.s.art()}
            if self.flat
            else {"Visible layers": self.merged(), "Current layer": self.s.art()}
        )
        if self.mask:
            sources["Selection"] = isolate(self.s.art(), self.mask).crop(
                self.mask.getbbox()
            )
        ExportDialog(self.owner, sources, self.s.settings).show()

    def start(self, incoming=None, *, moving=False, duplicate=False):
        if not self.editable() or self.transform:
            return
        self.original = self.s.art()
        try:
            self.transform = Transform(
                self.original,
                None if incoming else self.mask,
                incoming,
                duplicate=duplicate,
            )
        except ValueError:
            return
        self.target = self.key()
        self.incoming = incoming is not None
        self.moving = moving
        if not moving:
            self.bar = QToolBar(self.owner)
            self.bar.setMovable(False)
            if self.flat:
                self.owner.addToolBarBreak()
            self.owner.addToolBar(self.bar)
            self.bar.addWidget(
                self.transform.toolbar(self.bar, self.update, self.apply, self.cancel)
            )
            self.bar.show()
            self.options()
        self.canvas.setFocus()
        self.update()

    def update(self):
        if not self.transform:
            return
        result = self.transform.render()
        if not self.flat:
            composite = Image.new("RGBA", result.size)
            for i, layer in enumerate(self.s.p.parts[self.s.part]):
                if layer.visible:
                    composite.alpha_composite(
                        result if i == self.s.layer else layer.image
                    )
            result = composite
        self.preview = ImageQt(result).copy()
        self.canvas.update()

    def cancel(self):
        self.transform = self.preview = self.drag = None
        self.points = []
        if self.bar:
            self.owner.removeToolBarBreak(self.bar)
            self.owner.removeToolBar(self.bar)
            self.bar.deleteLater()
            self.bar = None
            self.options()
        self.canvas.update()

    def write(self, image, label):
        if image.tobytes() != self.s.art().tobytes():
            self.s.begin_art_edit(label)
            self.s.art().paste(image)
            self.s.commit_edit()
            self.s.refresh()

    def apply(self):
        t = self.transform
        if not t:
            return
        if (
            t.clipped()
            and QMessageBox.question(
                self.owner,
                tr("Free Transform"),
                tr("Pixels outside the canvas will be discarded. Continue?"),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            if self.moving:
                self.cancel()
            return
        if (
            self.original is not self.s.art()
            or self.key() != self.target
            or not self.editable()
        ):
            self.cancel()
            return
        result = t.render()
        mask = t.transformed_mask() if self.mask and not self.incoming else None
        self.cancel()
        if result.tobytes() != self.s.art().tobytes():
            self.s.begin_art_edit("Move" if self.moving else "Free Transform")
            self.s.art().paste(result)
            self.select(mask)
            self.s.commit_edit()
            self.s.refresh()
        else:
            self.select(mask)

    def pointer(self, stage, event):
        s = self.s
        if not self.transform and not self.points and s.tool not in (*SELECT, "Move"):
            return False
        x, y = self.canvas.point(event)
        mods = event.modifiers()
        if stage == "press":
            self.canvas.setFocus()
            if not self.transform:
                s.stop()
                self.sync()
                if s.tool in SELECT:
                    self.operation = (
                        2
                        if mods & Qt.AltModifier
                        else 1
                        if mods & Qt.ShiftModifier
                        else self.mode.currentIndex()
                    )
                    self.points = [(x, y)]
                elif not self.mask or (
                    0 <= x < s.art().width
                    and 0 <= y < s.art().height
                    and self.mask.getpixel((int(x), int(y)))
                ):
                    self.start(moving=True, duplicate=bool(mods & Qt.AltModifier))
                    self.drag = (x, y, 0, 0)
            elif not self.moving:
                self.transform.press(
                    x, y, self.canvas.sheet().width() / s.art().width, mods
                )
        elif self.points:
            if s.tool == "Lasso" or len(self.points) == 1:
                self.points.append((x, y))
            else:
                self.points[-1] = (x, y)
            if stage == "release":
                region = Image.new("L", s.art().size)
                draw = ImageDraw.Draw(region)
                if s.tool == "Lasso":
                    if len(self.points) > 2:
                        draw.polygon(self.points, fill=255)
                else:
                    a, b = self.points[0]
                    if abs(a - x) >= 1 and abs(b - y) >= 1:
                        draw.rectangle(
                            (
                                int(min(a, x)),
                                int(min(b, y)),
                                int(max(a, x)) - 1,
                                int(max(b, y)) - 1,
                            ),
                            fill=255,
                        )
                if self.operation:
                    old = self.mask or Image.new("L", region.size)
                    region = (
                        ImageChops.lighter
                        if self.operation == 1
                        else ImageChops.subtract
                    )(old, region)
                self.points = []
                self.select(region)
            self.canvas.update()
        elif self.transform:
            if self.moving and self.drag:
                a, b, oldx, oldy = self.drag
                dx, dy = x - a, y - b
                if mods & Qt.ShiftModifier:
                    dx, dy = (dx, 0) if abs(dx) > abs(dy) else (0, dy)
                if self.snap.isChecked():
                    dx, dy = round(dx), round(dy)
                self.transform.nudge(dx - oldx, dy - oldy)
                self.drag = a, b, dx, dy
                if stage == "release":
                    self.apply()
            elif not self.moving:
                self.transform.move(x, y, mods)
                if stage == "release":
                    self.transform.release()
            self.update()
        return True

    def draw(self, p, sheet):
        p.save()
        scale = sheet.width() / self.s.art().width
        if self.preview:
            p.fillRect(sheet, QColor("#e9e7de"))
            p.drawImage(sheet, self.preview)
        p.translate(sheet.topLeft())
        if self.transform:
            if not self.moving:
                self.transform.draw(p, scale)
        else:
            p.scale(scale, scale)
            for colour in ("white", "black"):
                pen = QPen(QColor(colour))
                pen.setCosmetic(True)
                if colour == "black":
                    pen.setDashPattern([4, 4])
                    pen.setDashOffset(self.phase)
                p.setPen(pen)
                if self.mask:
                    p.drawPath(self.path)
                if self.points:
                    poly = QPolygonF([QPointF(*point) for point in self.points])
                    if self.s.tool == "Lasso":
                        p.drawPolyline(poly)
                    else:
                        p.drawRect(poly.boundingRect())
        p.restore()
