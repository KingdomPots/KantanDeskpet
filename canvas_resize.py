"""Temporary, source-pixel component edits shared by Inspector and Paint."""
from copy import copy

from PIL.ImageQt import ImageQt
from PySide6.QtCore import QPointF, QRectF, Qt, QSignalBlocker, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDoubleSpinBox,
                               QFormLayout, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from component_inspector import InspectorNumber, PropertyLabel
from deskpet import LIMBS, MAX_COMPONENT, SIZE, LayerCropError, canvas_offset, default_anchor
from localization import tr


def outline(project, name, pose):
    if name in LIMBS:
        return project.limb_outline(name, pose[name])
    x, y, w, h = project.box(name)
    return [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]


class CanvasPreview(QWidget):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.setMinimumSize(128, 132)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.dragging = False
        self.marker = None
        tile = QPixmap(16, 16)
        tile.fill(QColor("#373f45"))
        painter = QPainter(tile)
        for pos in (0, 8):
            painter.fillRect(pos, pos, 8, 8, QColor("#444c52"))
        painter.end()
        self.tile = tile

    def paintEvent(self, event):
        d = self.dialog
        project = d.preview or d.source
        name = d.name
        w, h, px, py, bend = project.geometry[name]
        posed = d.posed.isChecked()
        width, height = (SIZE, SIZE) if posed else (w, h)
        self.zoom = min((self.width()-28)/width, (self.height()-28)/height)
        rect = QRectF(0, 0, width*self.zoom, height*self.zoom)
        rect.moveCenter(QRectF(self.rect()).center())
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#191d21"))
        p.drawTiledPixmap(rect.toRect(), self.tile)
        p.drawPixmap(rect, d.image, QRectF(d.image.rect()))
        p.setRenderHint(QPainter.Antialiasing)
        def point(x, y):
            return rect.topLeft() + QPointF(x, y)*self.zoom
        p.setPen(QPen(QColor("#9cdac5"), 1))
        p.drawRect(rect)
        self.marker = None
        if posed:
            p.drawPolygon(QPolygonF([point(*xy) for xy in outline(project, name, d.pose)]))
            for limb in LIMBS:
                joints = [point(*xy) for xy in project.joints(limb, d.pose[limb])]
                p.setPen(QPen(QColor("#167d9e"), 2))
                p.drawPolyline(QPolygonF(joints))
                p.setBrush(QColor("#9cdac5"))
                for pt in joints:
                    p.drawEllipse(pt, 3, 3)
        else:
            ow, oh, ox, oy, _ = d.source.geometry[name]
            p.setPen(QPen(QColor("#efba6d"), 1, Qt.DashLine))
            p.drawRect(QRectF(point(px-ox, py-oy), point(px-ox+ow, py-oy+oh)))
            p.setPen(QPen(QColor("#132d36"), 1))
            p.setBrush(QColor("#9cdac5"))
            p.drawEllipse(point(px, py), 4, 4)
            if name in LIMBS:
                self.marker = point(px, py+bend)
                p.setBrush(QColor("#efba6d"))
                p.drawEllipse(self.marker, 5, 5)
                self.origin = point(px, py).y()
            elif name == "Body":
                x, y, bw, bh = project.box(name)
                for ax, ay in project.attachments.values():
                    p.drawEllipse(point((ax-x)*w/bw, (ay-y)*h/bh), 3, 3)
        p.end()

    def mousePressEvent(self, event):
        if (event.button() == Qt.LeftButton and self.marker is not None and self.dialog.preview
                and (event.position()-self.marker).manhattanLength() <= 12):
            self.dialog.advanced.setChecked(True)
            self.dragging = True

    def mouseMoveEvent(self, event):
        if self.dragging and event.buttons() & Qt.LeftButton:
            self.dialog.bend.setValue(round((event.position().y()-self.origin)*2/self.zoom)/2)
        else:
            self.dragging = False
            near = self.marker is not None and (event.position()-self.marker).manhattanLength() <= 12
            self.setCursor(Qt.SizeVerCursor if near else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event):
        self.dragging = False


class ResizeDialog(QDialog):
    def __init__(self, studio):
        super().__init__(studio.painter if studio.painter.isVisible() else studio)
        self.source, self.name = studio.p, studio.part
        self.pose = studio.current_pose().copy()
        self.setWindowTitle(tr("Resize canvas") + " · " + tr(self.name))
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        layout.addLayout(row, 1)
        self.canvas = CanvasPreview(self)
        row.addWidget(self.canvas, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        controls = QWidget()
        scroll.setWidget(controls)
        row.addWidget(scroll)
        options = QVBoxLayout(controls)
        options.setContentsMargins(4, 0, 6, 0)
        w, h, _, py, bend = self.source.geometry[self.name]
        self.custom_bend = bend if self.name in LIMBS and bend != (h-py)/2 else None
        self.w = InspectorNumber(None, "Width", 1, MAX_COMPONENT)
        self.h = InspectorNumber(None, "Height", 1, MAX_COMPONENT)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        options.addLayout(form)
        for field, value in ((self.w, w), (self.h, h)):
            field.setValue(value)
            field.setSuffix(" px")
            form.addRow(field.label, field)
        self.posed = QCheckBox(tr("Pose"))
        options.addWidget(self.posed)
        self.move = QCheckBox(tr("Move joints with body"))
        self.move.setChecked(studio.inspector.move_joints.isChecked())
        self.move.setVisible(self.name == "Body")
        options.addWidget(self.move)
        self.advanced = QCheckBox(tr("Advanced"))
        options.addWidget(self.advanced)
        self.more = QWidget()
        more = QVBoxLayout(self.more)
        more.setContentsMargins(0, 0, 0, 0)
        more.addWidget(QLabel(tr("Keep fixed")))
        grid = QGridLayout()
        grid.setSpacing(2)
        more.addLayout(grid)
        self.anchors = QButtonGroup(self)
        ax, ay = default_anchor(self.name)
        for i, glyph in enumerate("↖↑↗←●→↙↓↘"):
            key = QToolButton()
            key.setText(glyph)
            key.setFixedSize(31, 26)
            key.setCheckable(True)
            key.setChecked(i == 3*ay+ax)
            hint = tr("Keep fixed") + " · " + glyph
            key.setAccessibleName(hint)
            key.setToolTip(hint)
            self.anchors.addButton(key, i)
            grid.addWidget(key, i//3, i%3)
        self.bend = QDoubleSpinBox()
        self.bend.setDecimals(1)
        self.bend.setSingleStep(0.5)
        self.bend.setSuffix(" px")
        self.bend.setKeyboardTracking(False)
        self.bend.setRange(1, MAX_COMPONENT)
        self.bend.setValue(bend)
        self.bend.setAccessibleName(tr("Bend"))
        if self.name in LIMBS:
            bend_row = QHBoxLayout()
            bend_row.addWidget(PropertyLabel(None, self.bend, "Bend"))
            bend_row.addWidget(self.bend, 1)
            more.addLayout(bend_row)
        options.addWidget(self.more)
        self.more.hide()
        self.advanced.toggled.connect(self.more.setVisible)
        note = QLabel(tr("This changes every action."))
        note.setWordWrap(True)
        options.addWidget(note)
        options.addStretch()
        scroll.setFixedWidth(max(202, self.move.sizeHint().width()+30 if self.name == "Body" else 0))
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.PlainText)
        self.message.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.message)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        caption = tr("Length") if self.name in LIMBS else tr("Scale")
        footer.addWidget(QLabel(f"{caption}  {self.source.effective_scale(self.name):.0%}"))
        footer.addStretch()
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.apply = QPushButton(tr("Apply"))
        self.apply.setObjectName("primary")
        self.apply.setDefault(True)
        self.apply.clicked.connect(self.accept)
        footer.addWidget(self.apply)
        self.render_timer = QTimer(self)
        self.render_timer.setSingleShot(True)
        self.render_timer.timeout.connect(self.render_preview)
        self.bend.valueChanged.connect(self.bend_changed)
        self.anchors.idClicked.connect(self.dimensions_changed)
        self.w.valueChanged.connect(self.rebuild)
        self.h.valueChanged.connect(self.dimensions_changed)
        self.move.toggled.connect(self.rebuild)
        self.posed.toggled.connect(self.rebuild)
        self.dimensions_changed()
        self.resize(540, 430)

    def anchor(self):
        i = self.anchors.checkedId()
        return i%3, i//3

    def accept(self):
        # Commit typed values even if Enter or accessibility bypasses focus-out.
        for field in (self.w, self.h, self.bend):
            field.interpretText()
        if self.preview is not None and self.apply.isEnabled():
            super().accept()

    def bend_changed(self, value):
        self.custom_bend = value
        self.rebuild()

    def dimensions_changed(self):
        w, h, _, py, _ = self.source.geometry[self.name]
        if self.name in LIMBS:
            _, dy = canvas_offset((w, h), (self.w.value(), self.h.value()), self.anchor())
            length = self.h.value()-py-dy
            with QSignalBlocker(self.bend):
                self.bend.setMaximum(max(1, length-1))
                self.bend.setValue(self.custom_bend if self.custom_bend is not None else length/2)
        self.rebuild()

    def rebuild(self):
        # Start with the original every time. Only the modified layers need new buffers.
        project = copy(self.source)
        project.geometry = project.geometry.copy()
        project.parts = project.parts.copy()
        project.attachments = project.attachments.copy()
        self.preview = None
        message = ""
        try:
            project.resize_component(self.name, self.w.value(), self.h.value(), self.anchor(),
                                     self.bend.value() if self.name in LIMBS else None,
                                     self.move.isChecked())
            self.preview = project
            if any(not (0 <= x <= SIZE and 0 <= y <= SIZE)
                   for name in project.parts for x, y in outline(project, name, self.pose)):
                message = tr("The current pose extends beyond the pet frame.")
        except LayerCropError as error:
            message = tr("Canvas would cut into layer {0}.").format(tr("Base") if error.layer == "Base" else error.layer)
        except ValueError as error:
            message = tr(str(error))
        self.message.setText(message)
        self.message.setVisible(bool(message))
        self.message.setStyleSheet("color:#efba6d" if self.preview else "color:#ffaca1")
        self.apply.setEnabled(self.preview is not None and project.geometry != self.source.geometry)
        if self.posed.isChecked() and hasattr(self, "image") and self.sender() is not self.posed:
            if not self.render_timer.isActive():
                self.render_timer.start(32)
        else:
            self.render_preview()

    def render_preview(self):
        self.render_timer.stop()
        project = self.preview or self.source
        image = (project.render("Idle", 0, False, self.pose) if self.posed.isChecked()
                 else project.component(self.name))
        self.image = QPixmap.fromImage(ImageQt(image))
        self.canvas.update()
