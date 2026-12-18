"""Native docking workspace shared by the flipbook and rig editors."""
import math
import time
from pathlib import Path
from hashlib import sha256
from artwork import Artwork

from PIL import Image, ImageOps
from PIL.ImageQt import ImageQt
from PySide6.QtCore import QPropertyAnimation, QEasingCurve, QEvent, QPoint, QPointF, QRectF, QSettings, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QInputDevice, QPointingDevice, QPolygonF, QColor, QGuiApplication, QIcon, QPainter, QPen, QPixmap, QKeySequence, QShortcut, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QBoxLayout, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog,
    QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
    QListView, QListWidget, QListWidgetItem, QMenu, QMessageBox,
    QPushButton, QSizePolicy, QSlider, QSpinBox, QStyle, QStyleOptionSlider, QStyledItemDelegate,
    QToolBar, QToolButton, QVBoxLayout, QWidget,
)

from localization import action_name, bind, on_language_change, product_name, tr
from about import add_help_menu, add_language_menu, show_about
from activity import Activity, PAUSED, WindowsInput
from companion import Companion
from chat_bubble import ChatBubble
from pet_identity import profile_for
from component_inspector import ComponentInspector
from state_assignments import AssignmentDialog, StatePicker
from workspace_docks import DockScrollArea, DockWindow
from deskpet import (A_POSE, ATTACHMENTS, CHEST, LIMBS, MAX_HOLD, MAX_LAYER_PIXELS, MAX_RIG_FRAMES, NECK, PARTS, PELVIS, RIG_FRAMES, SIZE,
                     PaintLayer, Project, blank, load_project, save_project)
from desktop_icons import IconScanner
from movement import (ICON_STATE, DesktopWindows, Movement,
                      exposed_edges, exposed_sides, icon_approach, icon_perches)
from paint_engine import PaintEngine
from project_storage import ProjectChanged, Recovery, library_folder, revision
from typing_preview import TypingPreview
from ui_icons import ICON_SIZE, command_button as button, decorate_button, icon
from workspace_style import STYLE


def pixmap(image):
    return QPixmap.fromImage(ImageQt(image))


class DocumentLabel(QLabel):
    """The document name can use spare toolbar space without pushing commands off it."""
    def sizeHint(self):
        return QSize(0, super().sizeHint().height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def set_path(self, path):
        self.name = path.name if path else ""
        self.setToolTip(str(path) if path else "")
        self.update_text()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_text()

    def update_text(self):
        self.setText(self.fontMetrics().elidedText(self.name, Qt.ElideMiddle, self.width()))


class ComponentRow(QStyledItemDelegate):
    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(max(32, option.fontMetrics.height() + 10))
        return size


class LayerList(QListWidget):
    def sizeHint(self):
        return QSize(182, 240)


class FrameSlider(QSlider):
    """Map clicks and key markers to the same handle span as Qt dragging."""
    keys = ()
    seeking = False

    def span(self):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        handle = self.style().subControlRect(QStyle.CC_Slider, option, QStyle.SC_SliderHandle, self)
        return handle, max(1, self.width() - handle.width())

    def seek(self, event):
        handle, span = self.span()
        x = round(event.position().x()) - handle.width() // 2
        self.setSliderPosition(QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), x, span))
        event.accept()

    def mousePressEvent(self, event):
        handle, _ = self.span()
        if event.button() == Qt.LeftButton and not handle.contains(event.position().toPoint()):
            # Native styles can apply a second page step after a groove click.
            self.seeking = True
            self.setSliderDown(True)
            self.seek(event)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.seeking:
            self.seek(event)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.seeking and event.button() == Qt.LeftButton:
            self.seek(event)
            self.seeking = False
            self.setSliderDown(False)
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        handle, span = self.span()
        painter = QPainter(self)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#9cdac5"))
        for frame in self.keys:
            x = handle.width() // 2 + QStyle.sliderPositionFromValue(
                self.minimum(), self.maximum(), frame, span)
            y = self.height() - 4
            painter.drawPolygon(QPolygonF([QPointF(x-3, y), QPointF(x, y-3),
                                           QPointF(x+3, y), QPointF(x, y+3)]))


class DrawingTile(QStyledItemDelegate):
    """Use the whole frame as a common reference so motion is visible between drawings."""
    def sizeHint(self, option, index):
        return QSize(82, 74)

    def paint(self, painter, option, index):
        painter.save()
        rect = option.rect.adjusted(2, 2, -2, -2)
        selected = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        painter.setPen(QColor("#8ccbb8" if selected else "#56646a" if hover else "#40494e"))
        painter.setBrush(QColor("#254640" if selected else "#30393e" if hover else "#292f34"))
        painter.drawRoundedRect(rect, 4, 4)
        art = index.data(Qt.DecorationRole)
        art.paint(painter, rect.adjusted(0, 1, 0, -19), Qt.AlignCenter)
        caption = rect.adjusted(4, rect.height()-20, -4, 0)
        painter.setPen(QColor("#b9f1dd" if selected else "#e4e8e8"))
        painter.drawText(caption, Qt.AlignLeft | Qt.AlignVCenter, str(index.row()+1))
        painter.setPen(QColor("#b9f1dd" if selected else "#adbabe"))
        duration = index.data(Qt.UserRole)
        available = caption.width() - painter.fontMetrics().horizontalAdvance(str(index.row()+1)) - 4
        if painter.fontMetrics().horizontalAdvance(duration) <= available:
            painter.drawText(caption, Qt.AlignRight | Qt.AlignVCenter, duration)
        if selected:
            painter.fillRect(rect.adjusted(4, 0, -4, 3-rect.height()), QColor("#9cdac5"))
        painter.restore()


class Canvas(QWidget):
    def __init__(self, studio):
        super().__init__()
        self.s = studio
        self.setMinimumSize(260, 260)
        self.setCursor(Qt.ArrowCursor)
        self.bone_handle = None
        self.pointer_position = None
        self.pen_down = False
        self.pressure = 1.0
        self.inverted = False
        if self.is_paint_surface():
            self.setMouseTracking(True)
            self.setTabletTracking(True)

    def is_paint_surface(self):
        return self.s.mode == "2D"

    def brush_preview(self):
        return (self.is_paint_surface() and self.pointer_position is not None
                and self.sheet().contains(self.pointer_position)
                and not self.s.playing and not self.s.artwork.transform
                and self.s.tool in ("Brush", "Pencil", "Eraser"))

    def sync_cursor(self):
        shape = Qt.BlankCursor if self.brush_preview() else Qt.ArrowCursor
        if self.cursor().shape() != shape:
            self.setCursor(shape)

    def track_pointer(self, position):
        if self.is_paint_surface():
            self.update_cursor_area()
            self.pointer_position = position
            self.sync_cursor()
            self.update_cursor_area()

    def update_cursor_area(self):
        if self.brush_preview():
            radius = self.s.size.value() * self.sheet().width() / (2 * self.s.art().width) + 4
            pos = self.pointer_position
            self.update(QRectF(pos.x()-radius, pos.y()-radius, 2*radius, 2*radius).toAlignedRect())

    def update_patch(self, left, top, width, height):
        sheet = self.sheet()
        scale = sheet.width() / self.s.art().width
        area = QRectF(sheet.x()+left*scale, sheet.y()+top*scale, width*scale, height*scale)
        self.update(area.toAlignedRect().adjusted(-1, -1, 1, 1))

    def enterEvent(self, event):
        self.track_pointer(event.position())
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.track_pointer(None)
        super().leaveEvent(event)

    def paint_brush_cursor(self, painter):
        if self.is_paint_surface():
            self.s.artwork.draw(painter, self.sheet())
        if not self.brush_preview():
            return
        radius = self.s.size.value() * self.sheet().width() / (2 * self.s.art().width)
        if self.pen_down and (self.inverted or self.s.tool != "Pencil"):
            radius *= 0.25 + 0.75 * self.pressure
        center = self.pointer_position
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#111417"), 2))
        painter.drawEllipse(center, radius, radius)
        painter.setPen(QPen(QColor("#ffffff"), 1))
        painter.drawEllipse(center, radius, radius)
        painter.setBrush(QColor("#111417"))
        painter.drawEllipse(center, 1.25, 1.25)
        painter.restore()

    def sheet(self):
        side = max(1, min(self.width(), self.height())-28)
        return QRectF((self.width()-side)/2, (self.height()-side)/2, side, side)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#191d21"))
        sheet = self.sheet()
        p.fillRect(sheet.translated(0, 3), QColor("#111517"))
        p.fillRect(sheet, QColor("#e9e7de"))
        p.drawPixmap(sheet, self.s.picture, QRectF(0, 0, SIZE, SIZE))
        if self.s.mode != "Skeletal" or self.s.playing:
            self.paint_brush_cursor(p)
            return
        factor = sheet.width()/SIZE
        def screen(point):
            return sheet.topLeft()+QPointF(*point)*factor

        if not self.s.pose_mode or self.s.part not in LIMBS:
            part = self.s.part
            x, y, w, h = self.s.p.box(part)
            p.setPen(QPen(QColor("#428675"), 1, Qt.DashLine))
            if part in LIMBS:
                p.drawPolygon(QPolygonF([screen(point) for point in
                                         self.s.p.limb_outline(part, self.s.p.rest_pose[part])]))
            else:
                p.drawRect(QRectF(sheet.x()+x*factor, sheet.y()+y*factor, w*factor, h*factor))

        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#3b7790"), 2))
        for start, end in ((NECK, CHEST), (CHEST, PELVIS)):
            p.drawLine(screen(start), screen(end))
        for joint in (NECK, CHEST, PELVIS):
            p.drawEllipse(screen(joint), 3, 3)
        for name in LIMBS:
            angles = self.s.current_pose()[name]
            selected = name == self.s.part
            p.setPen(QPen(QColor("#167d9e" if selected else "#3b7790"), 3 if selected else 2))
            root, middle, tip = map(screen, self.s.p.joints(name, angles))
            p.drawLine(screen(CHEST if name.endswith("arm") else PELVIS), root)
            p.drawLine(root, middle)
            p.drawLine(middle, tip)
            for point in (root, middle, tip):
                p.drawEllipse(point, 4, 4)

    def scene_point(self, event):
        sheet = self.sheet()
        pos = event.position()
        x = (pos.x()-sheet.x()) * SIZE / sheet.width()
        y = (pos.y()-sheet.y()) * SIZE / sheet.height()
        return x, y

    def point(self, event):
        return self.scene_point(event)

    def start_pointer(self, event):
        if self.s.mode == "2D":
            self.setFocus()
            if not self.s.artwork.pointer("press", event):
                self.s.press(*self.point(event), self.pressure, self.inverted)
            return
        if self.s.playing:
            self.s.toggle()
        x, y = self.scene_point(event)
        handles = []
        for name in LIMBS:
            angles = self.s.current_pose()[name]
            joints = self.s.p.joints(name, angles)
            for index in ((1, 2) if self.s.pose_mode else (0, 1, 2)):
                jx, jy = joints[index]
                handles.append((math.hypot(x-jx, y-jy), name, index))
        distance, name, index = min(handles)
        if distance <= 10 * SIZE / self.sheet().width():
            self.s.select_subject(name)
            self.bone_handle = name, index
        else:
            name = self.s.p.component_at(x, y, self.s.current_pose())
            if name:
                self.s.select_subject(name)

    def move_pointer(self, event):
        if self.is_paint_surface() and self.s.artwork.pointer("move", event):
            return
        if self.bone_handle:
            name, index = self.bone_handle
            x, y = self.scene_point(event)
            if index == 0:
                bx, by, width, height = self.s.p.box("Body")
                def clamp(value, start, extent, margin):
                    margin = min(margin, extent//2)
                    return max(0, min(SIZE-1, max(start+margin, min(start+extent-margin, round(value)))))
                point = clamp(x, bx, width, 5), clamp(y, by, height, 7)
                if self.s.p.attachments[name] != point:
                    self.s.begin_edit("Move limb attachment")
                    self.s.p.attachments[name] = point
                    self.s.inspector.sync_anchor(point)
                    self.s.draw()
                return
            angles = self.s.current_pose()[name]
            px, py = self.s.p.joints(name, angles)[index-1]
            if math.hypot(x-px, y-py) < 1:
                return
            angle = math.degrees(math.atan2(px-x, y-py))
            if index == 2:
                angle -= angles[0]
            slider = self.s.upper if index == 1 else self.s.lower
            slider.setValue(round((angle+180) % 360-180))
        elif self.s.dragging:
            self.s.queue_point(*self.point(event), self.pressure)

    def end_pointer(self, event):
        if self.is_paint_surface() and self.s.artwork.pointer("release", event):
            return
        if self.bone_handle:
            self.bone_handle = None
            self.s.commit_edit()
        else:
            self.s.release(*self.point(event), self.pressure)

    def tabletEvent(self, event):
        # Accept native tip events so Qt does not synthesize a second mouse stroke.
        event.accept()
        kind = event.type()
        if kind == QEvent.TabletPress and event.button() == Qt.LeftButton:
            self.pen_down = True
            self.inverted = event.pointerType() == QPointingDevice.PointerType.Eraser
            self.pressure = 1.0
        if self.pen_down and event.pointingDevice().capabilities() & QInputDevice.Capability.Pressure:
            # Pen-up often carries zero. Keep the last contact width to the endpoint.
            if kind != QEvent.TabletRelease or event.pressure() > 0:
                self.pressure = max(0.0, min(1.0, event.pressure()))
        self.track_pointer(event.position())
        if not self.pen_down:
            return
        if kind == QEvent.TabletPress and event.button() == Qt.LeftButton:
            self.start_pointer(event)
        elif kind == QEvent.TabletMove:
            self.move_pointer(event)
        elif kind == QEvent.TabletRelease and event.button() == Qt.LeftButton:
            self.end_pointer(event)
            self.pen_down = self.inverted = False
            self.pressure = 1.0
            self.update_cursor_area()

    def mouseDoubleClickEvent(self, event):
        if self.is_paint_surface() and self.s.artwork.transform and self.s.artwork.transform.contains(*self.point(event)):
            self.s.artwork.apply()
        else:
            self.mousePressEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton and self.is_paint_surface() and self.s.artwork.transform:
            self.s.artwork.transform.context_menu(self, event.globalPosition().toPoint())
        if event.button() == Qt.LeftButton:
            self.start_pointer(event)

    def mouseMoveEvent(self, event):
        self.track_pointer(event.position())
        if event.buttons() & Qt.LeftButton:
            self.move_pointer(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.end_pointer(event)


class ComponentCanvas(Canvas):
    def is_paint_surface(self):
        return True

    def sheet(self):
        w, h = self.s.art().size
        scale = max(0.01, min((self.width()-28)/w, (self.height()-28)/h))
        return QRectF((self.width()-w*scale)/2, (self.height()-h*scale)/2, w*scale, h*scale)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#191d21"))
        sheet = self.sheet()
        p.fillRect(sheet, QColor("#e9e7de"))
        image = pixmap(self.s.p.component(self.s.part))
        p.drawPixmap(sheet, image, QRectF(image.rect()))
        self.paint_brush_cursor(p)

    def point(self, event):
        sheet = self.sheet()
        pos = event.position()
        w, h = self.s.art().size
        return (pos.x()-sheet.x())*w/sheet.width(), (pos.y()-sheet.y())*h/sheet.height()

    def start_pointer(self, event):
        self.setFocus()
        if not self.s.artwork.pointer("press", event):
            self.s.press(*self.point(event), self.pressure, self.inverted)


class ComponentPainter(DockWindow):
    def __init__(self, studio):
        super().__init__(studio)
        self.s = studio
        self.resize(QSize(1000, 650).boundedTo(self.screen().availableGeometry().size() - QSize(24, 48)))
        self.setWindowFlag(Qt.Window, True)
        self.setStyleSheet(STYLE)
        self.canvas = ComponentCanvas(studio)
        self.setCentralWidget(self.canvas)
        studio.build_tools(self)
        layers = self.panel("Paint layers", Qt.RightDockWidgetArea)
        self.layers = LayerList()
        self.layers.currentRowChanged.connect(self.select_layer)
        self.layers.itemChanged.connect(self.toggle_layer)
        layers.addWidget(self.layers, 1)
        controls = QHBoxLayout()
        layers.addLayout(controls)
        button("Add layer", self.add_layer, controls, "plus", compact=True)
        button("Rename layer", self.rename_layer, controls, "file-pen-line", compact=True)
        button("Raise layer", lambda: self.move_layer(1), controls, "chevron-up", compact=True)
        button("Lower layer", lambda: self.move_layer(-1), controls, "chevron-down", compact=True)
        self.remove = button("Remove layer", self.remove_layer, controls, "trash-2", compact=True)
        self.resize_button = button("Resize canvas…", studio.resize_canvas, layers, "resize-canvas")
        self.hint = QLabel()
        self.statusBar().addWidget(self.hint)
        self.build_panel_menu()
        add_help_menu(self)
        self.restore_workspace(studio.settings, "paint")
        studio.artwork.install(bind(self.menuBar().addMenu("Edit"), "setTitle", "Edit"))

    def refresh(self):
        layers = self.s.p.parts[self.s.part]
        self.setWindowTitle(tr(self.s.part) + " · " + tr("Paint"))
        with QSignalBlocker(self.layers):
            self.layers.clear()
            for layer in reversed(layers):
                item = QListWidgetItem(QIcon(pixmap(layer.image)), tr("Base") if layer.name == "Base" else layer.name)
                item.setCheckState(Qt.Checked if layer.visible else Qt.Unchecked)
                self.layers.addItem(item)
            self.layers.setCurrentRow(len(layers)-1-self.s.layer)
        self.remove.setEnabled(len(layers)>1)
        self.draw()

    def draw(self):
        layer = self.s.p.parts[self.s.part][self.s.layer]
        w, h = layer.image.size
        status = tr("Free Transform") if self.s.artwork.transform else (
            tr("Show this layer to paint on it") if not layer.visible else tr("{name} · {w} × {h} px").format(name=tr("Base") if layer.name == "Base" else layer.name, w=w, h=h)
        )
        self.hint.setText(status)
        self.canvas.sync_cursor()
        self.canvas.update()

    def select_layer(self, row):
        if row >= 0:
            self.s.finish_stroke()
            self.s.layer = self.layers.count()-1-row
            self.s.artwork.sync()
            self.draw()

    def toggle_layer(self, item):
        index = self.layers.count()-1-self.layers.row(item)
        self.s.finish_stroke()
        layers = self.s.p.parts[self.s.part]
        layer = layers[index]
        visible = item.checkState() == Qt.Checked
        if visible != layer.visible:
            self.s.begin_edit("Change layer visibility")
            layers[index] = PaintLayer(layer.name, layer.image, visible)
            self.finish_layer_edit()

    def add_layer(self):
        layers = self.s.p.parts[self.s.part]
        w, h = layers[0].image.size
        if self.s.p.layer_pixels()+w*h > MAX_LAYER_PIXELS:
            QMessageBox.warning(self, tr("Add layer"), tr("Canvas is too large."))
            return
        self.s.finish_stroke()
        self.s.begin_edit("Add paint layer")
        self.s.layer += 1
        layers.insert(self.s.layer, PaintLayer(tr("Paint {n}").format(n=len(layers)), blank(layers[0].image.size)))
        self.finish_layer_edit()

    def rename_layer(self):
        layers = self.s.p.parts[self.s.part]
        layer = layers[self.s.layer]
        name, ok = QInputDialog.getText(self, tr("Rename layer"), tr("Layer name"), text=layer.name)
        if ok and name.strip() and name.strip() != layer.name:
            self.s.finish_stroke()
            layer = layers[self.s.layer]
            self.s.begin_edit("Rename paint layer")
            layers[self.s.layer] = PaintLayer(name.strip(), layer.image, layer.visible)
            self.finish_layer_edit()

    def move_layer(self, distance):
        layers = self.s.p.parts[self.s.part]
        index = self.s.layer
        target = index+distance
        if 0 <= target < len(layers):
            self.s.finish_stroke()
            self.s.begin_edit("Reorder paint layer")
            layers[index], layers[target] = layers[target], layers[index]
            self.s.layer = target
            self.finish_layer_edit()

    def remove_layer(self):
        layers = self.s.p.parts[self.s.part]
        if len(layers) > 1:
            self.s.finish_stroke()
            self.s.begin_edit("Remove paint layer")
            del layers[self.s.layer]
            self.s.layer = min(self.s.layer, len(layers)-1)
            self.finish_layer_edit()

    def finish_layer_edit(self):
        self.s.commit_edit()
        self.s.refresh()

    def closeEvent(self, event):
        self.s.finish_stroke()
        if self.s.artwork.transform:
            self.s.artwork.apply()
            if self.s.artwork.transform:
                event.ignore()
                return
        self.save_workspace(self.s.settings, "paint")
        self.s.refresh()
        super().closeEvent(event)


class Pet(QLabel):
    def __init__(self, studio):
        super().__init__(studio, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.s = studio
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("background:transparent")
        self.setFixedSize(SIZE, SIZE)
        self.move(300, 200)
        self.typing_preview = TypingPreview(self)
        self.chat_bubble = ChatBubble(self)
        self.reaction = None
        self.reaction_since = 0
        self.explore = False
        self.dragging = False
        self.offset = None
        self.motion = Movement()
        self.windows = DesktopWindows()
        self.icon_scanner = IconScanner()
        self.icon_wait_until = 0
        self.perch_enabled = False
        self.motion_screen = None
        self.scan_at = 0
        self.motion_state, self.motion_since = None, 0
        self.motion_timer = QTimer(self)
        self.motion_timer.setInterval(16)
        self.motion_timer.timeout.connect(self.advance)

    def move_pet(self, x, y):
        point = QPoint(round(x), round(y))
        if point != self.pos():
            self.move(point)
            self.typing_preview.reposition()

    def jump(self):
        if not hasattr(self, "hop"):
            self.hop = QPropertyAnimation(self, b"pos", self)
            self.hop.setDuration(460)
            self.hop.setEasingCurve(QEasingCurve.InOutSine)
        if self.hop.state() == QPropertyAnimation.Running:
            return
        self.hop.setStartValue(self.pos())
        self.hop.setKeyValueAt(0.5, QPoint(self.x(), max(self.screen().availableGeometry().top(), self.y() - 48)))
        self.hop.setEndValue(self.pos())
        self.hop.start()

    def start_motion(self):
        if self.explore:
            self.ground = self.s.p.ground_contact()
            self.icon_scanner.start()
            self.drop()

    def stop_motion(self):
        self.motion_timer.stop()
        self.icon_scanner.stop()
        self.motion_state = None
        self.dragging = False
        self.offset = None

    def set_explore(self, enabled):
        self.explore = enabled
        self.stop_motion()
        self.start_motion()
        self.s.draw()

    def drop(self):
        self.motion.drop(self.x() + self.ground_x(), self.y() + self.ground[1])
        self.perch_enabled = True
        self.tick_at = time.monotonic()
        self.icon_wait_until = self.tick_at
        self.scan_at = 0
        self.set_motion_state("Falling")
        self.motion_timer.start()

    def ground_x(self):
        return self.ground[0] if self.motion.direction > 0 else SIZE - self.ground[0]

    def set_motion_state(self, state):
        if self.motion_state != state:
            self.motion_state, self.motion_since = state, time.monotonic()
            self.s.draw()

    def advance(self):
        if self.s.companion and self.s.companion.isVisible():
            self.tick_at = time.monotonic()
            return
        if self.dragging:
            return
        now = time.monotonic()
        point = QPoint(round(self.motion.x), round(self.motion.y))
        screen = QGuiApplication.screenAt(point) or self.screen()
        area = screen.availableGeometry()
        floor = area.bottom() + 1
        bounds = (area.left(), area.top(), area.right() + 1, floor)
        if now >= self.scan_at or screen != self.motion_screen:
            windows = self.windows.windows()
            self.ledges = self.windows.ledges(screen, windows)
            self.sides = self.windows.sides(screen, windows)
            self.icon_rects = self.windows.logical_rects(screen, self.icon_scanner.icons)
            self.window_rects = self.windows.logical_rects(screen, windows)
            self.perches = icon_perches(self.icon_rects, self.window_rects, bounds)
            self.motion_screen = screen
            self.scan_at = now + 0.04
        if self.motion.support is None:
            self.motion.x = min(max(self.motion.x, area.left()), area.right())
        previous = self.motion.phase
        landing = self.s.p.rules["Landing"]
        playing_landing = (self.motion_state == "Landing" and landing is not None
                           and now - self.motion_since < self.s.p.duration(landing))
        dt = now - self.tick_at
        perched = self.is_perched()
        icon_edges = self.perches if self.perch_enabled or perched else []
        self.motion.step(dt, self.ledges + icon_edges, floor,
                         walk=not playing_landing and not perched, sides=self.sides)
        self.tick_at = now
        if self.motion.phase != "Falling" or perched:
            self.perch_enabled = False
        phase = self.motion.phase
        if (phase == "Standing" and previous == "Standing" and not playing_landing
                and self.motion.support is None and self.motion.y == floor):
            phase = self.inspect_icon(bounds, floor, now, dt)
        self.move_pet(self.motion.x - self.ground_x(), self.motion.y - self.ground[1])
        if phase == "Standing" and previous in ("Falling", "Hopping", "Climbing"):
            self.set_motion_state("Landing")
        elif phase != "Standing" or not playing_landing:
            self.set_motion_state(ICON_STATE if self.is_perched() else
                                  None if phase == "Standing" else phase)

    def is_perched(self):
        key = self.motion.support
        return isinstance(key, tuple) and key[0] == "icon"

    def inspect_icon(self, bounds, floor, now, dt):
        target = icon_approach(self.motion.x, floor, self.ground, SIZE, self.icon_rects,
                               self.window_rects, bounds)
        if target is None:
            return "Standing"
        if self.motion_state == ICON_STATE:
            return ICON_STATE if now - self.motion_since < 2 else "Standing"
        if now < self.icon_wait_until:
            return "Standing"
        x, direction, _ = target
        distance = x - self.motion.x
        if abs(distance) <= 1:
            self.motion.direction = direction
            self.icon_wait_until = now + 12
            return ICON_STATE
        self.motion.direction = 1 if distance > 0 else -1
        step = min(abs(distance), 48 * min(dt, 0.05))
        self.motion.x += self.motion.direction * step
        return "Walking"
    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.s.edit()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.offset = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if self.offset is not None and event.buttons() & Qt.LeftButton:
            target = event.globalPosition().toPoint() - self.offset
            if not self.dragging and (target - self.pos()).manhattanLength() < QGuiApplication.styleHints().startDragDistance():
                return
            self.dragging = True
            if self.explore:
                self.set_motion_state("Carried")
            self.move_pet(target.x(), target.y())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self.explore and self.dragging:
                self.drop()
            self.dragging = False
            self.offset = None

    def build_menu(self):
        menu = QMenu(self)
        chat = self.s.companion
        if chat and chat.isVisible():
            menu.addAction(icon("message-circle"), tr("Close chat"), chat.hide)
        else:
            menu.addAction(icon("message-circle"), tr("Open chat"), lambda: self.s.show_companion())
        menu.addAction(icon("pencil"), tr("Open Studio"), self.s.edit)
        menu.addSeparator()
        clips = menu.addMenu(icon("play"), tr("Animations"))
        for name in self.s.names():
            clips.addAction(action_name(name).replace("&", "&&"), lambda checked=False, n=name: self.s.manual_pet_action(n))
        movement = menu.addMenu(tr("Movement"))
        for label, enabled in (("Stay here", False), ("Explore", True)):
            action = movement.addAction(tr(label), lambda checked=False, enabled=enabled: self.set_explore(enabled))
            action.setCheckable(True)
            action.setChecked(self.explore == enabled)
        follow = menu.addAction(icon("activity"), tr("Follow activity"))
        follow.setCheckable(True)
        follow.setChecked(self.s.activity_timer.isActive())
        follow.triggered.connect(lambda on: self.s.follow_activity() if on else self.s.manual_pet_action(self.s.p.rules["Idle"]))
        preview = menu.addAction(icon("keyboard"), tr("Typing preview"))
        preview.setCheckable(True)
        preview.setChecked(self.s.typing_preview_enabled)
        bind(preview, "setToolTip", "Show recent text edits beside the pet while you type in other apps.")
        preview.toggled.connect(self.s.toggle_typing_preview)
        menu.setToolTipsVisible(True)
        menu.addSeparator()
        voice = menu.addMenu(icon("volume-2"), tr("Voice"))
        speak = voice.addAction(tr("Speak replies"))
        speak.setCheckable(True)
        if chat:
            speak.setChecked(chat.read_replies.isChecked())
        else:
            profile = profile_for(self.s.companion_settings, self.s.path)
            speak.setChecked(self.s.companion_settings.value(f"profiles/{profile}/readReplies", False, type=bool))
        speak.triggered.connect(lambda on: self.s.get_companion().read_replies.setChecked(on))
        stop = voice.addAction(tr("Stop speech"))
        stop.setEnabled(chat is not None)
        if chat:
            stop.triggered.connect(chat.stop_voice)
        menu.addAction(icon("settings-2"), tr("Settings"), lambda: self.s.show_companion(settings=True))
        add_language_menu(menu)
        menu.addSeparator()
        menu.addAction(tr("About"), lambda: show_about(self))
        menu.addAction(tr("Quit pet"), self.s.quit_pet)
        return menu

    def contextMenuEvent(self, event):
        self.show_menu(event.globalPos())
        event.accept()

    def show_menu(self, position):
        menu = self.build_menu()
        menu.exec(position)
        menu.deleteLater()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.s.edit()

    def closeEvent(self, event):
        event.ignore()
        self.s.edit()


class BehaviourScene(QWidget):
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.setFixedSize(560, 460)
        self.platform = QRectF(175, 315, 210, 60)
        self.upper = QRectF(392, 222, 137, 142)
        self.platform_visible = True
        self.upper_visible = False
        self.marking = False
        self.drag = None
        self.motion = Movement()
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.advance)
        self.drop()

    def drop(self):
        self.ground = self.studio.p.ground_contact()
        self.motion.drop(280, self.ground[1] + 12)
        self.phase, self.started = "Falling", time.monotonic()
        self.tick_at = self.started
        self.update()

    def advance(self):
        if self.marking:
            return
        now = time.monotonic()
        windows = [(key, (r.left(), r.top(), r.right(), r.bottom()))
                   for key, r in self.visible_platforms()]
        bounds = (0, 0, 560, 435)
        edges = list(exposed_edges(windows, bounds))
        previous = self.motion.phase
        landing = self.studio.p.rules["Landing"]
        playing_landing = (self.phase == "Landing" and landing is not None
                           and now - self.started < self.studio.p.duration(landing))
        self.motion.step(now - self.tick_at, edges, 435, walk=not playing_landing,
                         sides=list(exposed_sides(windows, bounds)))
        self.tick_at = now
        phase = self.motion.phase
        if phase == "Standing" and previous in ("Falling", "Hopping", "Climbing"):
            phase = "Landing"
        elif phase != "Falling" and playing_landing:
            phase = "Landing"
        if self.phase != phase:
            self.phase = phase
            self.started = now
        self.update()

    def visible_platforms(self):
        if self.upper_visible:
            yield "upper", self.upper
        if self.platform_visible:
            yield "preview", self.platform

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1c2024"))
        project = self.studio.p
        if self.marking:
            p.drawPixmap(160, 100, pixmap(project.render("Idle", 0, False)))
            x, y = project.ground_contact()
            p.setPen(QPen(QColor("#70e4bf"), 2))
            p.drawEllipse(QPoint(160 + x, 100 + y), 5, 5)
            return
        p.fillRect(QRectF(0, 435, 560, 25), QColor("#3c4e4a"))
        for _, platform in reversed(list(self.visible_platforms())):
            p.fillRect(platform, QColor("#3c4e4a"))
            p.fillRect(QRectF(platform.x(), platform.y(), platform.width(), 4), QColor("#70b69f"))
        elapsed = time.monotonic() - self.started
        action = project.rules.get(self.phase)
        if action is None or (self.phase == "Landing" and elapsed >= project.duration(action)):
            action = project.rules["Idle"]
        image = project.render(action, elapsed, True, loop=project.loops[action] and self.phase != "Landing")
        x = self.ground[0]
        if self.motion.direction < 0:
            image, x = ImageOps.mirror(image), SIZE - x
        p.drawPixmap(round(self.motion.x - x), round(self.motion.y - self.ground[1]), pixmap(image))

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        point = event.position()
        if self.marking and QRectF(160, 100, SIZE + 1, SIZE + 1).contains(point):
            self.studio.set_ground((int(point.x() - 160), int(point.y() - 100)))
            self.update()
        elif not self.marking:
            for _, platform in self.visible_platforms():
                if platform.contains(point):
                    self.drag = platform, point - platform.topLeft()
                    break

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            platform, offset = self.drag
            point = event.position() - offset
            platform.moveTo(min(max(point.x(), 0), 560 - platform.width()),
                            min(max(point.y(), 40), 435 - min(platform.height(), 90)))

    def mouseReleaseEvent(self, event):
        self.drag = None


class ProjectEdit(QUndoCommand):
    def __init__(self, studio, label, before, after):
        super().__init__(label)
        self.studio, self.before, self.after = studio, before, after
        self.applied = True

    def redo(self):
        if not self.applied:
            self.studio.restore_edit(self.after)
        self.applied = True

    def undo(self):
        self.studio.restore_edit(self.before)
        self.applied = False


class Studio(DockWindow):
    def __init__(self, mode, settings=None, *, project=None, path=None, version=None):
        super().__init__()
        self.mode = mode
        self.p = project if project is not None else Project(mode)
        self.action, self.frame, self.part = "Idle", 0, "Head"
        self.layer = self.p.preferred_layer(self.part)
        self.painter = None
        self.resize_dialog = None
        self.tool, self.colour = "Brush", "#524039"
        self.path = path
        self.saved_version = (path, version) if path is not None else None
        self.recovery = Recovery()
        self.recovery_timer = QTimer(self)
        self.recovery_timer.setInterval(15000)
        self.recovery_timer.timeout.connect(self.autosave)
        self.recovery_timer.start()
        self.artwork = None
        self.history = QUndoStack(self)
        self.history.setUndoLimit(100)
        self.pending_edit = None
        self.playing = self.dragging = False
        self.pending_points = []
        self.stroke_timer = QTimer(self)
        self.stroke_timer.setSingleShot(True)
        self.stroke_timer.setTimerType(Qt.PreciseTimer)
        self.stroke_timer.setInterval(4)
        self.stroke_timer.timeout.connect(self.flush_points)
        self.rig_timer = QTimer(self)
        self.rig_timer.setSingleShot(True)
        self.rig_timer.setInterval(60)
        self.rig_timer.timeout.connect(self.draw)
        self.started = 0
        self.pose_mode = False
        self.pose = self.p.pose_at("Idle", 0)
        self.pet_action = "Idle"
        self.pet_trigger = None
        self.activity = Activity()
        self.input = WindowsInput()
        self.activity_timer = QTimer(self)
        self.activity_timer.setInterval(16)
        self.activity_timer.timeout.connect(self.poll_activity)
        self.picture = QPixmap()
        self.settings = settings if settings is not None else QSettings("Kantan", "Deskpet " + mode)
        self.companion_settings = settings if settings is not None else QSettings("Kantan", "Deskpet Companion")
        self.companion = None
        self.typing_preview_enabled = False
        self.resize(QSize(1100, 760).boundedTo(self.screen().availableGeometry().size() - QSize(24, 48)))
        self.setStyleSheet(STYLE)
        on_language_change(self, self.retranslate)
        self.canvas = Canvas(self)
        self.setCentralWidget(self.canvas)
        self.engine = PaintEngine(self)
        self.build_toolbar()
        if mode == "2D":
            self.build_tools(self)
            self.build_timeline()
        else:
            self.painter = ComponentPainter(self)
            self.build_components()
            self.build_pose_timeline()
        self.build_menus()
        self.timeline_dock.dockLocationChanged.connect(self.orient_timeline)
        self.restore_workspace(self.settings, "main")
        self.pet = Pet(self)
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.draw)
        self.refresh()
        if self.mode == "Skeletal":
            self.refresh_pose_controls()

    def retranslate(self):
        self.update_document_title()
        if self.mode == "Skeletal":
            self.update_key_list()
        self.refresh()

    def update_document_title(self):
        name = self.path.name if self.path else ""
        self.brand.setText(tr(self.mode))
        title = product_name() + " " + tr(self.mode)
        self.setWindowTitle((name + " — " if name else "") + title + "[*]")
        self.document.set_path(self.path)

    def build_toolbar(self):
        bar = QToolBar()
        bar.setMovable(False)
        bar.setObjectName("Project")
        self.addToolBar(bar)
        self.toolbar = bar
        logo = QLabel()
        logo.setPixmap(QIcon(str(Path(__file__).parent / "icons/Deskpet.ico")).pixmap(20, 20))
        bar.addWidget(logo)
        brand = self.brand = QLabel()
        brand.setObjectName("brand")
        bar.addWidget(brand)
        bar.addSeparator()
        bar.setIconSize(ICON_SIZE)
        bar.setToolButtonStyle(Qt.ToolButtonIconOnly)
        commands = [
            ("Open", "folder-open", self.open, "Open project (Ctrl+O)"),
            ("Save", "save", self.save, "Save project (Ctrl+S)"),
        ]
        if self.mode == "2D":
            commands.append(("Import art", "image-plus", self.import_art, "Import art (Ctrl+I)"))
            commands.append(("Export art", "art-out", self.export_art, "Export art (Ctrl+Shift+E)"))
        for text, name, fn, tooltip in commands:
            action = bar.addAction(icon(name), text, fn)
            bind(action, "setText", text)
            bind(action, "setToolTip", tooltip)
        self.document = DocumentLabel()
        self.document.setObjectName("viewStatus")
        self.document.setMargin(4)
        self.document.setTextFormat(Qt.PlainText)
        self.document.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.document.setAlignment(Qt.AlignCenter)
        self.document_action = bar.addWidget(self.document)
        self.update_document_title()
        self.play_button = decorate_button(QPushButton(), "play", "Play", "Preview the selected action")
        self.play_button.clicked.connect(self.toggle)
        bar.addWidget(self.play_button)
        desktop = decorate_button(QPushButton(), "monitor-up", "Desktop pet",
                                  "Show the pet on your desktop", "#182d27")
        desktop.setObjectName("primary")
        desktop.clicked.connect(self.desktop)
        bar.addWidget(desktop)

    def build_tools(self, window):
        layout = window.panel("Paint tools", Qt.LeftDockWidgetArea)
        layout.setSpacing(3)
        layout.setContentsMargins(7, 4, 7, 4)
        grid = QGridLayout()
        grid.setSpacing(3)
        layout.addLayout(grid)
        self.tools = QButtonGroup(self)
        self.tool_buttons = {}
        tools = (
            ("Brush", "B", "brush"), ("Pencil", "P", "pencil"),
            ("Eraser", "E", "eraser"), ("Fill", "G", "paint-bucket"),
            ("Eyedropper", "I", "pipette"),
            ("Move", "V", "move"), ("Rectangular marquee", "M", "marquee"), ("Lasso", "L", "lasso"),
        )
        for i, (name, key, asset) in enumerate(tools):
            b = QToolButton()
            b.setObjectName("iconCommand")
            decorate_button(b, asset, name, f"{name} ({key})")
            QShortcut(QKeySequence(key), window, lambda n=name: self.set_tool(n))
            b.setCheckable(True)
            b.clicked.connect(lambda checked, n=name: self.set_tool(n))
            grid.addWidget(b, i//5, i%5)
            self.tools.addButton(b)
            self.tool_buttons[name] = b
        self.tool_buttons["Brush"].setChecked(True)
        transform = QToolButton()
        transform.setObjectName("iconCommand")
        decorate_button(transform, "transform", "Free Transform", "Free Transform (Ctrl+T)")
        transform.clicked.connect(lambda: self.artwork.command(self.artwork.start))
        grid.addWidget(transform, 1, 3)
        self.brush_options = QWidget()
        layout.addWidget(self.brush_options)
        brush = QVBoxLayout(self.brush_options)
        brush.setContentsMargins(0,0,0,0)
        brush.setSpacing(2)
        self.size = self.slider(brush, "Size", 1, 64, 4, " px")
        self.size.valueChanged.connect(self.update_paint_cursor)
        self.hardness = self.slider(brush, "Hardness", 0, 100, 85, "%")
        self.artwork = Artwork(self, window, layout)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.undo_button = button("Undo", self.undo_edit, row, "undo-2", compact=True, tooltip="Undo (Ctrl+Z)")
        self.redo_button = button("Redo", self.redo_edit, row, "redo-2", compact=True, tooltip="Redo (Ctrl+Y)")
        row.addStretch()
        if window is not self:
            button("Import art", self.import_art, row, "image-plus", compact=True, tooltip="Import art (Ctrl+I)")
            button("Export art", self.export_art, row, "art-out", compact=True, tooltip="Export art (Ctrl+Shift+E)")
        layout.addStretch()
        layout = window.panel("Colour palette", Qt.LeftDockWidgetArea)
        layout.parentWidget().setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.colour_button = button("", self.pick, layout)
        self.set_colour(self.colour)
        palette = QHBoxLayout()
        palette.setSpacing(3)
        layout.addLayout(palette)
        for c in ("#28292e","#fff8e8","#edba93","#dc8492","#9db8dc","#81bba7"):
            b = QPushButton()
            b.setFixedSize(21, 21)
            b.setToolTip(c)
            on_language_change(b, lambda b=b, c=c: b.setAccessibleName(tr("Use colour {c}").format(c=c)))
            b.setAccessibleName(tr("Use colour {c}").format(c=c))
            b.setStyleSheet(f"background:{c};border:1px solid #686c70")
            b.clicked.connect(lambda checked=False, value=c: self.set_colour(value))
            palette.addWidget(b)
        palette.addStretch()
        layout.addStretch()

    def slider(self, layout, name, low, high, value, suffix):
        row = QHBoxLayout()
        layout.addLayout(row)
        row.addWidget(bind(QLabel(), "setText", name))
        row.addStretch()
        label = QLabel(str(value)+tr(suffix))
        label.setObjectName("value")
        row.addWidget(label)
        s = FrameSlider(Qt.Horizontal) if name == "Frame" else QSlider(Qt.Horizontal)
        bind(s, "setAccessibleName", name)
        s.setRange(low, high)
        s.setValue(value)
        s.valueChanged.connect(lambda v: label.setText(str(v)+tr(suffix)))
        on_language_change(label, lambda: label.setText(str(s.value())+tr(suffix)))
        layout.addWidget(s)
        return s

    def build_components(self):
        layout = self.panel("Components", Qt.LeftDockWidgetArea)
        self.subjects = LayerList()
        self.subjects.setObjectName("components")
        self.subjects.setUniformItemSizes(True)
        self.subjects.setItemDelegate(ComponentRow(self.subjects))
        self.subjects.setIconSize(QSize(20, 20))
        layout.addWidget(self.subjects)
        self.subjects.currentItemChanged.connect(
            lambda item, previous: self.select_subject(item.data(Qt.UserRole)) if item else None)
        self.subjects.itemDoubleClicked.connect(self.paint_component)
        layout = self.panel("Inspector", Qt.RightDockWidgetArea)
        self.inspector = ComponentInspector(self)
        layout.addWidget(self.inspector)
        self.reset_rig_button = button("Reset full A-pose", self.reset_rig_pose, layout, "rotate-ccw")
        bind(self.reset_rig_button, "setToolTip", "Restore all joint positions, angles and proportions")
        self.upper, self.lower = self.inspector.upper, self.inspector.lower
        self.scale = self.inspector.scale

    def timeline_columns(self, title):
        dock = self.panel(title, Qt.BottomDockWidgetArea)
        self.timeline_dock = self.panels[-1]
        self.timeline_scroll = DockScrollArea(self.timeline_dock.widget())
        self.timeline_dock.setWidget(self.timeline_scroll)
        columns = QHBoxLayout()
        self.timeline_layout = columns
        columns.setSpacing(8)
        dock.addLayout(columns)
        controls = QWidget()
        self.timeline_controls = controls
        controls.setObjectName("timelineActions")
        controls.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        columns.addWidget(controls)
        group = QGridLayout(controls)
        group.setContentsMargins(0, 0, 8, 0)
        group.setSpacing(4)
        group.setAlignment(Qt.AlignVCenter)
        self.motion = QComboBox()
        self.motion.setFixedWidth(170)
        bind(self.motion, "setAccessibleName", "Animation")
        self.motion.setToolTip(tr("Select animation"))
        self.motion.currentIndexChanged.connect(lambda i: self.choose_motion(self.motion.itemData(i)))
        group.addWidget(self.motion, 0, 0)
        self.state_picker = StatePicker(self)
        self.state_picker.setFixedWidth(170)
        group.addWidget(self.state_picker, 1, 0)
        create, edit = QHBoxLayout(), QHBoxLayout()
        create.setSpacing(3)
        edit.setSpacing(3)
        group.addLayout(create, 0, 1)
        group.addLayout(edit, 1, 1)
        button("Add action", self.add_action, create, "plus", compact=True)
        button("Duplicate action", self.duplicate_action, create, "copy", compact=True)
        self.rename_button = button("Rename action", self.rename_action, edit, "file-pen-line", compact=True)
        self.remove_action_button = button("Remove action", self.remove_action, edit, "trash-2", compact=True)
        timing = QHBoxLayout()
        group.addLayout(timing, 2, 0, 1, 2)
        if self.mode == "Skeletal":
            self.clip_length = QSpinBox()
            self.clip_length.setRange(1, MAX_RIG_FRAMES)
            bind(self.clip_length, "setSuffix", " frames")
            self.clip_length.setFixedWidth(110)
            self.clip_length.setFixedHeight(27)
            bind(self.clip_length, "setAccessibleName", "Action length at 12 fps")
            self.clip_length.setKeyboardTracking(False)
            bind(self.clip_length, "setToolTip", "Delete later keys before shortening the clip past them")
            self.clip_length.valueChanged.connect(self.set_clip_length)
            timing.addWidget(self.clip_length)
            timing.addWidget(bind(QLabel(), "setText", "12 fps"))
        self.loop_action = bind(QCheckBox(), "setText", "Loop")
        bind(self.loop_action, "setToolTip", "Loop playback")
        self.loop_action.toggled.connect(self.set_action_loop)
        timing.addWidget(self.loop_action)
        timing.addStretch()
        track = QVBoxLayout()
        columns.addLayout(track, 1)
        return track

    def prepare_layout(self, settings):
        if settings.value("timelineSide", False, type=bool):
            self.orient_timeline(Qt.RightDockWidgetArea)

    def reset_layout(self):
        self.orient_timeline(Qt.BottomDockWidgetArea)
        super().reset_layout()

    def orient_timeline(self, area):
        # A side dock needs the selectors above the track, otherwise the
        # minimum width of the horizontal strip crowds out the canvas.
        if area == Qt.NoDockWidgetArea:
            return
        side = area in (Qt.LeftDockWidgetArea, Qt.RightDockWidgetArea)
        direction = QBoxLayout.TopToBottom if side else QBoxLayout.LeftToRight
        self.timeline_layout.setDirection(direction)
        self.track_row.setDirection(direction)
        self.timeline_controls.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed if side else QSizePolicy.Preferred)
        self.timeline_controls.setStyleSheet(
            "QWidget#timelineActions {border-right:0; border-bottom:1px solid #464e53;}" if side else "")
        self.timeline_controls.layout().setContentsMargins(0, 0, 0 if side else 8, 6 if side else 0)
        if self.mode == "2D":
            self.timeline.setWrapping(side)
            self.timeline.setResizeMode(QListView.Adjust)
            self.timeline.setMaximumHeight(16777215 if side else 90)
            self.timeline.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if side else Qt.ScrollBarAlwaysOff)
        else:
            self.track_row.setAlignment(Qt.AlignTop if side else Qt.Alignment())
        self.timeline_scroll.widget().layout().activate()
        self.timeline_scroll.side = side
        self.timeline_scroll.updateGeometry()

    def refresh_animation_controls(self):
        names = list(self.names())
        self.state_picker.sync()
        with QSignalBlocker(self.loop_action):
            self.loop_action.setChecked(self.p.loops[self.action])
        for b in (self.rename_button, self.remove_action_button):
            b.setEnabled(self.action != "Idle")
        with QSignalBlocker(self.motion):
            self.motion.clear()
            for name in names:
                if self.mode == "2D":
                    self.motion.addItem(QIcon(pixmap(self.p.actions[name][0])), action_name(name), name)
                else:
                    self.motion.addItem(action_name(name), name)
            self.motion.setCurrentIndex(self.motion.findData(self.action))
            for i in range(self.motion.count()):
                self.motion.setItemData(i, self.motion.itemText(i), Qt.ToolTipRole)
            self.motion.setToolTip(tr("Select animation") + " · " + action_name(self.action))
        if self.mode == "Skeletal":
            with QSignalBlocker(self.clip_length):
                self.clip_length.setMinimum(max(self.p.clips[self.action], default=0)+1)
                self.clip_length.setValue(self.p.lengths[self.action])
            self.sync_scrubber_range()

    def sync_scrubber_range(self, frame=None):
        self.scrubber.valueChanged.disconnect(self.scrub)
        self.scrubber.setMaximum(self.p.lengths[self.action]-1)
        if frame is not None:
            self.scrubber.setValue(frame)
        self.scrubber.valueChanged.connect(self.scrub)

    def set_animation_value(self, label, mapping, key, value):
        if mapping[key] != value:
            self.reset_edit()
            self.begin_edit(label)
            mapping[key] = value
            self.commit_edit()
            self.refresh()

    def assign_states(self, rules):
        if rules != self.p.rules:
            if self.playing:
                self.toggle()
            self.reset_edit()
            self.begin_edit("Assign states")
            self.p.rules = rules.copy()
            self.commit_edit()
            self.state_picker.sync()

    def manage_states(self):
        dialog = AssignmentDialog(self)
        if dialog.exec():
            self.assign_states(dialog.rules())
        dialog.deleteLater()

    def set_action_loop(self, enabled):
        self.set_animation_value("Change playback", self.p.loops, self.action, enabled)

    def set_clip_length(self, frames):
        self.set_animation_value("Change clip length", self.p.lengths, self.action, frames)

    def set_frame_hold(self, ticks):
        self.set_animation_value("Change frame hold", self.p.holds[self.action], self.frame, ticks)

    def build_timeline(self):
        layout = self.timeline_columns("Timeline")
        self.track_row = QHBoxLayout()
        self.track_row.setSpacing(8)
        layout.addLayout(self.track_row)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.track_row.addLayout(row)
        tools = QVBoxLayout()
        tools.setAlignment(Qt.AlignVCenter)
        tools.setSpacing(4)
        row.addLayout(tools)
        transport, edit = QHBoxLayout(), QHBoxLayout()
        transport.setSpacing(3)
        edit.setSpacing(3)
        tools.addLayout(transport)
        tools.addLayout(edit)
        self.prev_frame = button("Previous frame", lambda: self.select_frame(self.frame-1),
                                 transport, "chevron-left", compact=True)
        self.frame_play = button("Play", self.toggle, transport, "play", compact=True)
        self.next_frame = button("Next frame", lambda: self.select_frame(self.frame+1),
                                 transport, "chevron-right", compact=True)
        button("Add frame", lambda: self.add_frame(False), edit, "plus", compact=True)
        button("Duplicate frame", lambda: self.add_frame(True), edit, "copy", compact=True)
        self.delete_frame = button("Remove frame", self.remove_frame, edit, "trash-2", compact=True)

        timing = QVBoxLayout()
        timing.setAlignment(Qt.AlignVCenter)
        timing.setSpacing(4)
        row.addLayout(timing)
        self.frame_label = QLabel()
        self.frame_label.setFixedHeight(26)
        self.frame_label.setAlignment(Qt.AlignCenter)
        timing.addWidget(self.frame_label)
        self.frame_hold = QSpinBox()
        self.frame_hold.setRange(1, MAX_HOLD)
        bind(self.frame_hold, "setSuffix", " × 200 ms")
        bind(self.frame_hold, "setPrefix", "Hold ")
        bind(self.frame_hold, "setAccessibleName", "Frame hold in 200 millisecond ticks")
        bind(self.frame_hold, "setToolTip", "How long this drawing stays on screen at 5 fps")
        self.frame_hold.setMinimumWidth(154)
        self.frame_hold.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.frame_hold.setFixedHeight(27)
        self.frame_hold.setKeyboardTracking(False)
        self.frame_hold.valueChanged.connect(self.set_frame_hold)
        timing.addWidget(self.frame_hold)

        self.timeline = QListWidget()
        bind(self.timeline, "setAccessibleName", "Animation frames")
        self.timeline.setItemDelegate(DrawingTile(self.timeline))
        self.timeline.setViewMode(QListView.IconMode)
        self.timeline.setFlow(QListView.LeftToRight)
        self.timeline.setMovement(QListView.Static)
        self.timeline.setWrapping(False)
        self.timeline.setMouseTracking(True)
        self.timeline.setHorizontalScrollMode(QListView.ScrollPerPixel)
        self.timeline.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.timeline.setGridSize(QSize(82, 74))
        self.timeline.setFixedHeight(90)
        self.timeline.setMinimumWidth(88)
        self.timeline.currentRowChanged.connect(self.select_frame)
        self.timeline.itemPressed.connect(self.stop_preview_on_frame)
        self.track_row.addWidget(self.timeline, 1)

    def stop_preview_on_frame(self, item):
        # Clicking the highlighted frame doesn't emit currentRowChanged.
        if self.playing:
            self.select_frame(self.timeline.row(item))

    def sync_drawing(self, index):
        self.frame = index
        self.artwork.sync()
        count = len(self.p.actions[self.action])
        with QSignalBlocker(self.timeline):
            self.timeline.setCurrentRow(index)
            self.timeline.scrollToItem(self.timeline.item(index))
        with QSignalBlocker(self.frame_hold):
            self.frame_hold.setValue(self.p.holds[self.action][index])
        self.prev_frame.setEnabled(index > 0)
        self.next_frame.setEnabled(index + 1 < count)
        self.delete_frame.setEnabled(count > 1)
        self.frame_label.setText(tr("Frame {i}/{n}    ·    {duration:g} s").format(i=index+1, n=count, duration=self.p.duration(self.action)))

    def build_pose_timeline(self):
        layout = self.timeline_columns("Animation timeline")
        self.track_row = QHBoxLayout()
        layout.addLayout(self.track_row)
        row = QHBoxLayout()
        self.track_row.addLayout(row)
        self.pose_toggle = bind(QCheckBox(), "setText", "Edit animation pose")
        self.pose_toggle.toggled.connect(self.set_pose_mode)
        row.addWidget(self.pose_toggle)
        self.auto_key = bind(QCheckBox(), "setText", "Auto Key")
        row.addWidget(self.auto_key)
        row = QHBoxLayout()
        self.track_row.addLayout(row, 1)
        button("Set key", self.set_key, row, "diamond", compact=True)
        button("Delete key", self.delete_key, row, "diamond-minus", compact=True)
        self.reset_frame_button = button("Reset frame pose", self.reset_frame_pose, row,
                                         "rotate-ccw", compact=True)
        self.reset_frame_button.setEnabled(False)
        row.addStretch()
        self.key_list = QComboBox()
        self.key_list.setMinimumContentsLength(10)
        self.key_list.setMinimumWidth(110)
        bind(self.key_list, "setToolTip", "Jump to a saved keyframe")
        self.key_list.activated.connect(
            lambda index: self.scrubber.setValue(self.key_list.itemData(index))
        )
        row.addWidget(self.key_list)
        self.scrubber = self.slider(layout, "Frame", 0, RIG_FRAMES-1, 0, "")
        self.scrubber.setMinimumHeight(28)
        self.scrubber.valueChanged.connect(self.scrub)

        self.update_key_list()

    def update_key_list(self):
        self.scrubber.keys = sorted(self.p.clips[self.action])
        self.scrubber.update()
        self.key_list.clear()
        for frame in self.scrubber.keys:
            self.key_list.addItem(tr("Key {frame}").format(frame=frame), frame)
        self.key_list.setCurrentIndex(self.key_list.findData(self.scrubber.value()))
        with QSignalBlocker(self.clip_length):
            self.clip_length.setMinimum(max(self.p.clips[self.action], default=0)+1)

    def set_pose_mode(self, enabled):
        self.stop()
        self.commit_edit()
        self.canvas.bone_handle = None
        self.pose_mode = enabled
        self.refresh_pose_controls()

    def current_pose(self):
        return self.pose if self.pose_mode else self.p.rest_pose

    def refresh_pose_controls(self):
        self.reset_frame_button.setEnabled(self.pose_mode)
        self.inspector.sync(self)
        self.draw()

    def scrub(self, frame):
        self.stop()
        self.commit_edit()
        self.pose_toggle.setChecked(True)
        self.pose = self.p.pose_at(self.action, frame)
        self.update_key_list()
        self.refresh_pose_controls()

    def start_property_drag(self, field):
        self.reset_edit()
        if field is self.scale and self.part == "Body":
            self.body_origin = self.p.box("Body"), self.p.attachments.copy()

    def finish_property_drag(self, field, start):
        if (field in (self.upper, self.lower) and field.value() != start
                and self.pose_mode and self.auto_key.isChecked()):
            self.set_key()
        self.commit_edit()

    def change_component_value(self, label, mapping, value):
        if mapping[self.part] == value:
            return
        self.begin_edit(label)
        mapping[self.part] = value
        if not self.canvas.bone_handle and not self.inspector.scrubbing:
            self.commit_edit()
        self.draw()

    def change_pose(self):
        if self.part not in LIMBS:
            return
        if not self.inspector.scrubbing:
            self.stop()
        name = self.part
        upper, lower = self.current_pose()[name]
        angles = (upper if self.sender() is self.lower else self.upper.value(),
                  lower if self.sender() is self.upper else self.lower.value())
        if self.pose_mode:
            self.pose[name] = angles
            if self.auto_key.isChecked() and not self.inspector.scrubbing:
                self.set_key()
            self.draw()
        else:
            self.change_component_value("Adjust rest pose", self.p.rest_pose, angles)

    def change_attachment(self):
        if self.part in LIMBS and not self.pose_mode:
            if not self.inspector.scrubbing:
                self.reset_edit()
            point = (self.inspector.x.value(), self.inspector.y.value())
            self.change_component_value("Move limb attachment", self.p.attachments, point)

    def resize_canvas(self):
        if self.artwork.transform:
            self.artwork.apply()
            if self.artwork.transform:
                return
        from canvas_resize import ResizeDialog
        if self.resize_dialog is not None:
            self.resize_dialog.raise_()
            self.resize_dialog.activateWindow()
            return
        self.reset_edit()
        dialog = self.resize_dialog = ResizeDialog(self)
        # A nested exec() blocks the Windows accessibility Invoke call until close.
        dialog.setWindowModality(Qt.ApplicationModal)
        dialog.finished.connect(self.finish_resize)
        dialog.show()

    def finish_resize(self, result):
        dialog, self.resize_dialog = self.resize_dialog, None
        dialog.deleteLater()
        if (result == QDialog.Accepted and dialog.preview is not None
                and dialog.source is self.p and dialog.name == self.part):
            self.begin_edit("Resize canvas")
            self.p.geometry = dialog.preview.geometry
            self.p.parts = dialog.preview.parts
            self.p.attachments = dialog.preview.attachments
            self.engine.last_surface = None
            self.commit_edit()
            self.refresh()

    def reset_component(self):
        self.reset_edit()
        if self.part in LIMBS and self.pose_mode:
            self.pose[self.part] = self.p.rest_pose[self.part]
            if self.auto_key.isChecked():
                self.set_key()
        else:
            self.begin_edit("Reset component")
            self.p.scales[self.part] = 1.0
            if self.part in LIMBS:
                self.p.attachments[self.part] = ATTACHMENTS[self.part]
                self.p.rest_pose[self.part] = A_POSE[self.part]
            self.commit_edit()
        self.refresh_pose_controls()

    def reset_rig_pose(self):
        self.stop()
        self.canvas.bone_handle = None
        self.commit_edit()
        self.pose_toggle.setChecked(False)
        self.begin_edit("Reset full A-pose")
        self.p.reset_rig_pose()
        self.commit_edit()
        self.refresh_pose_controls()
        self.refresh()

    def reset_frame_pose(self):
        if self.playing:
            self.scrub(self.scrubber.value())
        self.stop()
        self.commit_edit()
        self.pose = self.p.rest_pose.copy()
        if self.auto_key.isChecked():
            self.set_key()
        self.refresh_pose_controls()

    def set_key(self):
        if self.playing:
            self.scrub(self.scrubber.value())
        if not self.pose_mode:
            self.pose = self.p.rest_pose.copy()
            self.pose_toggle.setChecked(True)
        frame = self.scrubber.value()
        if self.p.clips[self.action].get(frame) == self.pose:
            return
        self.begin_edit("Set keyframe")
        self.p.clips[self.action][frame] = dict(self.pose)
        if not self.canvas.bone_handle:
            self.commit_edit()
        self.update_key_list()
        self.draw()

    def delete_key(self):
        self.stop()
        self.commit_edit()
        frame = self.scrubber.value()
        if frame in self.p.clips[self.action]:
            self.begin_edit("Delete keyframe")
            del self.p.clips[self.action][frame]
            self.commit_edit()
            self.scrub(frame)

    def build_menus(self):
        file = bind(self.menuBar().addMenu("File"), "setTitle", "File")
        for label, shortcut, fn in [("Open…","Ctrl+O",self.open),("Save","Ctrl+S",self.save),
                                   ("Save as…","Ctrl+Shift+S",lambda: self.save(True)),
                                   ("Import art…","Ctrl+I",self.import_art)]:
            bind(file.addAction(label, shortcut, fn), "setText", label)
        edit = bind(self.menuBar().addMenu("Edit"), "setTitle", "Edit")
        self.undo_action = edit.addAction("Undo", "Ctrl+Z", self.undo_edit)
        bind(self.undo_action, "setText", "Undo")
        self.undo_action.setIcon(icon("undo-2"))
        self.redo_action = edit.addAction("Redo", self.redo_edit)
        bind(self.redo_action, "setText", "Redo")
        self.redo_action.setIcon(icon("redo-2"))
        self.redo_action.setShortcuts(["Ctrl+Y", "Ctrl+Shift+Z"])
        self.history.indexChanged.connect(self.update_history_controls)
        if self.mode == "2D":
            self.artwork.install(edit)
        bind(file.addAction("Export art…", self.export_art), "setText", "Export art…")
        if self.mode == "Skeletal":
            self.toolbar.insertSeparator(self.document_action)
            for command in (self.undo_action, self.redo_action):
                self.toolbar.insertAction(self.document_action, command)
        QShortcut(QKeySequence("Ctrl+Space"), self, self.toggle)
        QShortcut(QKeySequence("Ctrl+Left"), self, lambda: self.step_frame(-1))
        QShortcut(QKeySequence("Ctrl+Right"), self, lambda: self.step_frame(1))
        if self.painter is not None:
            for key, handler in (("Ctrl+Z", self.undo_edit), ("Ctrl+Y", self.redo_edit),
                                 ("Ctrl+Shift+Z", self.redo_edit), ("Ctrl+S", self.save),
                                 ("Ctrl+I", self.import_art)):
                QShortcut(QKeySequence(key), self.painter, handler)
        self.build_panel_menu()
        behaviour = bind(self.menuBar().addMenu("Behaviour"), "setTitle", "Behaviour")
        bind(behaviour.addAction("Manage all states…", self.manage_states), "setText", "Manage all states…")
        bind(behaviour.addAction("Movement preview…", self.preview_movement), "setText", "Movement preview…")

        settings = bind(self.menuBar().addMenu("Settings"), "setTitle", "Settings")
        add_language_menu(settings)
        add_help_menu(self)

    def set_ground(self, point):
        self.begin_edit("Set ground contact")
        self.p.ground = point
        self.commit_edit()

    def preview_movement(self):
        self.finish_stroke()
        self.commit_edit()
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("Movement preview"))
        layout = QVBoxLayout(dialog)
        scene = BehaviourScene(self)
        hint = QLabel(tr("Drop the pet, then drag or hide the platform."))
        layout.addWidget(hint)
        layout.addWidget(scene)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        drop = QPushButton(tr("Drop pet"))
        drop.clicked.connect(scene.drop)
        platform = QCheckBox(tr("Show platform"))
        platform.setChecked(True)
        upper = QCheckBox(tr("Show upper ledge"))
        bind(upper, "setToolTip", "Raise it for a climb or bring it closer in height for a hop.")
        marker = QPushButton(tr("Set ground contact"))
        marker.setCheckable(True)
        reset = QPushButton(tr("Auto contact"))
        bind(reset, "setToolTip", "Use the bottom of the Idle artwork")
        reset.hide()

        def show_platform(visible):
            scene.platform_visible = visible

        def mark(enabled):
            scene.marking = enabled
            scene.drag = None
            drop.setVisible(not enabled)
            platform.setVisible(not enabled)
            upper.setVisible(not enabled)
            reset.setVisible(enabled)
            hint.setText(tr("Click where the pet's feet meet the ground.") if enabled else
                         tr("Drop the pet, then drag or hide the platform."))
            scene.drop()

        def reset_marker():
            self.set_ground(None)
            scene.update()

        platform.toggled.connect(show_platform)
        upper.toggled.connect(lambda visible: setattr(scene, "upper_visible", visible))
        marker.toggled.connect(mark)
        reset.clicked.connect(reset_marker)
        for widget in (drop, platform, upper, marker, reset):
            tools.addWidget(widget)
        scene.timer.start()
        dialog.exec()
        scene.timer.stop()
        dialog.deleteLater()

    def names(self):
        return self.p.animations

    def art(self):
        if self.mode == "2D":
            return self.p.actions[self.action][self.frame]
        return self.p.parts[self.part][self.layer].image

    def refresh(self):
        self.artwork.sync()
        flat = self.mode == "2D"
        if not flat:
            with QSignalBlocker(self.subjects):
                names = list(reversed(PARTS))
                if not self.subjects.count():
                    self.subjects.addItems(names)
                for index, name in enumerate(names):
                    self.subjects.item(index).setData(Qt.UserRole, name)
                    self.subjects.item(index).setText(tr(name))
                    self.subjects.item(index).setIcon(QIcon(pixmap(self.p.component(name))))
                self.subjects.setCurrentRow(names.index(self.part))
        if flat:
            frames = self.p.actions[self.action]
            with QSignalBlocker(self.timeline):
                self.timeline.clear()
                for i, im in enumerate(frames):
                    hold = self.p.holds[self.action][i]
                    duration = tr("{n} ms").format(n=hold*200) if hold < 5 else tr("{n:g} s").format(n=hold/5)
                    item = QListWidgetItem(QIcon(pixmap(im)), tr("Frame {i}, {duration}").format(i=i+1, duration=duration))
                    item.setData(Qt.UserRole, duration)
                    item.setToolTip(item.text())
                    self.timeline.addItem(item)
            self.sync_drawing(self.frame)
        else:
            self.inspector.sync(self)
        self.refresh_animation_controls()
        if self.painter is not None and self.painter.isVisible():
            self.painter.refresh()
        self.update_history_controls()
        self.draw()

    def draw(self):
        self.rig_timer.stop()
        elapsed = time.monotonic()-self.started
        if self.pet.isVisible():
            movement = self.p.rules.get(self.pet.motion_state)
            if self.pet.reaction in self.p.loops and not self.pet.dragging:
                image = self.p.render(self.pet.reaction, time.monotonic() - self.pet.reaction_since, True,
                                      loop=self.p.loops[self.pet.reaction])
            elif movement:
                image = self.p.render(movement, time.monotonic() - self.pet.motion_since, True,
                                      loop=self.pet.motion_state != "Landing" and self.p.loops[movement])
            else:
                loop = self.p.loops[self.pet_action] and self.pet_trigger not in ("Wake up", PAUSED)
                image = self.p.render(self.pet_action, elapsed, True, loop=loop)
            if self.pet.explore and self.pet.motion.direction < 0:
                image = ImageOps.mirror(image)
            if self.pet.explore and self.pet.is_perched():
                image = image.copy()
                image.paste((0, 0, 0, 0), (0, self.pet.ground[1], SIZE, SIZE))
        elif self.playing and self.mode == "2D":
            loop = self.p.loops[self.action]
            index = self.p.drawing_index(self.action, elapsed, loop)
            if index != self.frame:
                self.sync_drawing(index)
            image = self.art()
            if not loop and elapsed >= self.p.duration(self.action):
                self.stop()
        elif self.playing:
            image = self.p.render(self.action, elapsed, True)
            frame = int(self.p.rig_frame(self.action, elapsed, self.p.loops[self.action]))
            self.scrubber.valueChanged.disconnect(self.scrub)
            self.scrubber.setValue(frame)
            self.key_list.setCurrentIndex(self.key_list.findData(frame))
            self.scrubber.valueChanged.connect(self.scrub)
        elif self.mode == "Skeletal":
            image = self.p.render(self.action, 0, False, self.pose if self.pose_mode else None)
        else:
            image = self.art()
        self.picture = pixmap(image)
        if self.pet.isVisible():
            self.pet.setPixmap(self.picture)
        else:
            self.canvas.sync_cursor()
            self.canvas.update()
        target = tr(self.part) if self.mode == "Skeletal" else tr("{action}   /   Frame {i}").format(action=action_name(self.action), i=self.frame+1)
        self.statusBar().showMessage(tr("Free Transform") if self.artwork.transform else
                                     tr("Playing") + "   /   " + action_name(self.action) if self.playing else
                                     tr("{action}   /   Pose   ·   {part}").format(action=action_name(self.action), part=tr(self.part)) if self.pose_mode else
                                     target if self.mode == "Skeletal" else
                                     f"{target}     ·     {tr(self.tool)}")
        if self.painter is not None and self.painter.isVisible():
            self.painter.draw()
        self.setWindowModified(self.dirty)

    def stop(self):
        self.finish_stroke()
        self.playing = False
        self.timer.stop()
        decorate_button(self.play_button, "play", "Play", "Preview the selected action")
        if self.mode == "2D":
            decorate_button(self.frame_play, "play", "Play", "Preview the selected action")

    def reset_edit(self):
        self.stop()
        self.dragging = False
        self.commit_edit()

    def select_subject(self, name):
        if not name:
            return
        self.reset_edit()
        if self.mode == "2D":
            self.action, self.frame = name, 0
        elif self.part != name:
            self.part = name
            self.layer = self.p.preferred_layer(name)
        self.refresh()

    def select_frame(self, index):
        if 0 <= index < len(self.p.actions[self.action]):
            self.reset_edit()
            self.sync_drawing(index)
            self.draw()

    def action_name(self, title, default=""):
        name, ok = QInputDialog.getText(self, tr(title), tr("Action name"), text=default)
        name = name.strip()
        if ok and name:
            if name not in self.names():
                return name
            QMessageBox.information(self, tr(title), tr("An action already uses that name."))
        return None

    def add_action(self):
        name = self.action_name("Add action")
        if name:
            self.create_action(name)

    def duplicate_action(self):
        default = tr("{name} copy").format(name=action_name(self.action))
        name = self.action_name("Duplicate action", default if default not in self.names() else "")
        if name:
            self.create_action(name, self.action)

    def create_action(self, name, source=None):
        self.reset_edit()
        self.begin_edit("Duplicate action" if source else "Add action")
        self.p.add_animation(name, source)
        self.select_action(name)
        self.commit_edit()

    def rename_action(self):
        if self.action == "Idle":
            return
        name = self.action_name("Rename action", self.action)
        if name:
            self.reset_edit()
            self.begin_edit("Rename action")
            self.p.rename_animation(self.action, name)
            self.action = name
            self.commit_edit()
            self.refresh()

    def remove_action(self):
        name = self.action
        if name == "Idle":
            return
        message = tr("Remove {name}? Assigned states will use their defaults.").format(name=action_name(name))
        if QMessageBox.question(self, tr("Remove action"), message) == QMessageBox.Yes:
            self.reset_edit()
            self.begin_edit("Remove action")
            self.p.remove_animation(name)
            self.select_action("Idle")
            self.commit_edit()

    def select_action(self, name):
        # Changing selection within a project edit must not commit that edit.
        self.action, self.frame = name, 0
        if self.mode == "Skeletal":
            self.sync_scrubber_range(0)
            self.pose = self.p.pose_at(name, 0)
            if not self.pose_mode:
                # Suppress the normal mode-switch handler while an edit is open.
                with QSignalBlocker(self.pose_toggle):
                    self.pose_toggle.setChecked(True)
                self.pose_mode = True
            self.update_key_list()
            self.refresh_pose_controls()
        self.refresh()

    def add_frame(self, duplicate):
        self.finish_stroke()
        image = self.art().copy() if duplicate else blank()
        self.reset_edit()
        self.begin_edit("Duplicate frame" if duplicate else "Add frame")
        holds = self.p.holds[self.action]
        hold = holds[self.frame] if duplicate else 1
        self.frame += 1
        self.p.actions[self.action].insert(self.frame, image)
        holds.insert(self.frame, hold)
        self.commit_edit()
        self.refresh()

    def remove_frame(self):
        frames = self.p.actions[self.action]
        if len(frames)>1 and QMessageBox.question(self,tr("Remove frame"),tr("Remove this frame?")) == QMessageBox.Yes:
            self.reset_edit()
            self.begin_edit("Remove frame")
            frames.pop(self.frame)
            self.p.holds[self.action].pop(self.frame)
            self.frame = min(self.frame,len(frames)-1)
            self.commit_edit()
            self.refresh()

    def proportion(self, value):
        if not self.inspector.scrubbing:
            self.finish_stroke()
        if self.part == "Body" and self.inspector.move_joints.isChecked():
            origin = self.body_origin if self.inspector.scrubbing else (self.p.box("Body"), self.p.attachments)
            self.begin_edit("Change proportion")
            self.p.scales["Body"] = value/100
            self.p.fit_joints(*origin)
            if not self.inspector.scrubbing:
                self.commit_edit()
            self.draw()
        else:
            self.change_component_value("Change proportion", self.p.scales, value/100)

    def choose_motion(self, name):
        if name:
            self.reset_edit()
            self.select_action(name)

    def paint_component(self, item):
        self.select_subject(item.data(Qt.UserRole))
        self.open_painter()

    def open_painter(self):
        self.stop()
        self.commit_edit()
        self.painter.show()
        self.painter.refresh()
        self.painter.raise_()
        self.painter.activateWindow()
        self.painter.canvas.setFocus()

    def release_companion(self):
        if self.companion is not None:
            self.companion.suspend()
            self.companion.close()
            self.companion.deleteLater()
            self.companion = None

    def get_companion(self):
        if self.companion is None:
            self.companion = Companion(self, self.companion_settings)
        return self.companion

    def show_companion(self, settings=False, expanded=False):
        if self.pet.isVisible():
            self.get_companion().open_chat(expanded=expanded, settings=settings)

    def quit_pet(self):
        # Restore the editor for its normal Save / Discard / Cancel flow.
        self.edit()
        self.close()

    def toggle_typing_preview(self, enabled):
        self.typing_preview_enabled = enabled
        if enabled and self.pet.isVisible():
            self.pet.typing_preview.start()
        else:
            self.pet.typing_preview.stop()

    def manual_pet_action(self, name):
        self.activity_timer.stop()
        self.pet_trigger = None
        self.pet_action, self.started = name, time.monotonic()
        self.draw()

    def follow_activity(self):
        self.input.previous = None
        self.activity = Activity()
        self.activity_timer.start()
        self.poll_activity()

    def poll_activity(self):
        now = time.monotonic()
        idle, presses = self.input.poll()
        wake = self.p.rules["Wake up"]
        pause = self.p.rules[PAUSED]
        state = self.activity.update(now, idle, presses, self.p.duration(wake),
                                     self.p.duration(pause) if pause else 0)
        action = self.p.rules[state] or self.p.rules["Idle"]
        if state != self.pet_trigger or action != self.pet_action:
            self.pet_trigger = state
            self.pet_action, self.started = action, now
            self.draw()

    def update_paint_cursor(self):
        canvas = self.painter.canvas if self.painter is not None else self.canvas
        canvas.sync_cursor()
        canvas.update()

    def set_tool(self, name):
        self.finish_stroke()
        if self.artwork.transform:
            self.artwork.apply()
            if self.artwork.transform:
                self.tool_buttons[self.tool].setChecked(True)
                return
        self.tool = name
        self.artwork.options()
        self.tool_buttons[name].setChecked(True)
        self.size.setEnabled(name in ("Brush","Pencil","Eraser"))
        self.hardness.setEnabled(name in ("Brush","Eraser"))
        self.draw()

    def set_colour(self, colour):
        self.colour = colour
        ink = "#18201f" if QColor(colour).lightness()>130 else "#ffffff"
        self.colour_button.setText(colour.upper())
        self.colour_button.setStyleSheet(f"background:{colour};color:{ink};font-weight:600")

    def pick(self):
        colour = QColorDialog.getColor(QColor(self.colour), self)
        if colour.isValid():
            self.set_colour(colour.name())

    def press(self, x, y, pressure=1.0, inverted=False):
        if self.mode == "Skeletal" and not self.p.parts[self.part][self.layer].visible:
            return
        if self.playing:
            self.stop()
            self.draw()
        else:
            self.finish_stroke()
        image = self.art()
        if not (0 <= x < image.width and 0 <= y < image.height):
            self.draw()
            return
        if self.tool == "Fill" and self.artwork.mask and not self.artwork.mask.getpixel((int(x),int(y))):
            return
        self.stroke_tool = "Eraser" if inverted and self.tool in ("Brush", "Pencil") else self.tool
        if self.tool != "Eyedropper":
            self.rig_timer.stop()
            self.begin_art_edit(self.stroke_tool)
        self.dragging = self.tool not in ("Fill","Eyedropper")
        self.last_sample = (x, y, pressure)
        self.apply_points([self.last_sample], first=True)
        if not self.dragging:
            self.commit_edit()
            self.refresh()

    def queue_point(self, x, y, pressure=1.0):
        sample = (x, y, pressure)
        if sample == self.last_sample:
            return
        self.last_sample = sample
        self.pending_points.append(sample)
        if not self.stroke_timer.isActive():
            self.stroke_timer.start()

    def flush_points(self):
        self.stroke_timer.stop()
        if self.pending_points:
            points, self.pending_points = self.pending_points, []
            self.apply_points(points)

    def finish_stroke(self):
        painted = self.dragging
        if self.dragging:
            self.flush_points()
            self.dragging = False

        if self.pending_edit and self.pending_edit[0] in ("Brush", "Pencil", "Eraser", "Import art"):
            self.commit_edit()
        if painted:
            if not self.artwork.mask:
                self.engine.finish(self.art())
            self.update_painted_art()

    def update_painted_art(self):
        # Stroke edits don't change the timeline or layer structure.
        if self.mode == "2D":
            thumbnail = QIcon(self.picture)
            self.timeline.item(self.frame).setIcon(thumbnail)
            if self.frame == 0:
                self.motion.setItemIcon(self.motion.currentIndex(), thumbnail)
        else:
            row = list(reversed(PARTS)).index(self.part)
            self.subjects.item(row).setIcon(QIcon(pixmap(self.p.component(self.part))))
            self.inspector.sync(self)
            if self.painter.isVisible():
                layers = self.painter.layers
                with QSignalBlocker(layers):
                    layers.item(layers.count()-1-self.layer).setIcon(QIcon(pixmap(self.art())))
            # Keep back-to-back strokes responsive while the component is live.
            self.rig_timer.start()

    def release(self, x, y, pressure=1.0):
        if self.dragging:
            self.queue_point(x, y, pressure)
            self.finish_stroke()

    def apply_points(self, points, *, first=False):
        mask = self.artwork.mask
        before = self.art().copy() if mask and self.tool != "Eyedropper" else None
        if mask and self.tool == "Fill":
            from PIL import ImageDraw
            x, y = map(int, points[0][:2])
            marker = (1,2,3,0) if before.getpixel((x,y)) != (1,2,3,0) else (4,5,6,0)
            self.art().paste(marker, (0,0,*before.size), ImageOps.invert(mask))
            ImageDraw.floodfill(self.art(), (x,y), QColor(self.colour).getRgb())
            self.art().paste(before, (0,0), ImageOps.invert(mask))
            return
        if first:
            value = self.engine.begin(self.art(), self.stroke_tool, self.size.value(),
                                      self.hardness.value(), self.colour, points)
        else:
            value = self.engine.sample(self.art(), self.stroke_tool, points)
        if before:
            self.art().paste(before, (0,0), ImageOps.invert(mask))
        if not value:
            return
        if self.tool == "Eyedropper":
            self.set_colour(value)
            self.set_tool("Brush")
        elif self.dragging:
            # Only the active paint surface needs live pixels. Rebuild the
            # bent limbs and other dependent views once the stroke finishes.
            if self.mode == "2D":
                self.picture = pixmap(self.art())
                self.canvas.update_patch(*value)
            else:
                self.painter.canvas.update_patch(*value)

    def import_art(self):
        if self.artwork.transform:
            return
        owner = self
        if self.mode == "Skeletal":
            if not self.painter.isVisible():
                self.open_painter()
            owner = self.painter
            if not self.p.parts[self.part][self.layer].visible:
                return
        path, _ = QFileDialog.getOpenFileName(owner, tr("Import art"), "", tr("Images (*.png *.jpg *.jpeg *.webp *.bmp)"))
        if not path:
            return
        try:
            with Image.open(path) as src:
                image = src.convert("RGBA")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, tr("Import art"), tr(str(exc)))
            return
        self.stop()
        image.thumbnail(self.art().size, Image.Resampling.LANCZOS)
        self.artwork.start(image)

    def export_art(self):
        if self.mode == "Skeletal" and not self.painter.isVisible():
            self.open_painter()
        self.artwork.command(self.artwork.export)

    @property
    def dirty(self):
        return not self.history.isClean() or self.pending_edit is not None

    def snapshot(self):
        # Artwork is copied on first write. Pose dictionaries are replaced when keyed.
        return (
            {name: frames.copy() for name, frames in self.p.actions.items()},
            {name: layers.copy() for name, layers in self.p.parts.items()},
            self.p.geometry.copy(), self.p.scales.copy(), self.p.attachments.copy(), self.p.rest_pose.copy(),
            {name: clip.copy() for name, clip in self.p.clips.items()},
            {name: holds.copy() for name, holds in self.p.holds.items()},
            self.p.lengths.copy(), self.p.loops.copy(), self.p.rules.copy(), self.p.ground,
            (self.action, self.frame, self.part, self.layer, self.pose_mode,
             self.scrubber.value() if self.mode == "Skeletal" else 0,
             self.artwork.mask if self.artwork.target == self.artwork.key() else None),
        )

    def begin_edit(self, label):
        if self.pending_edit is not None and self.pending_edit[0] != label:
            self.commit_edit()
        if self.pending_edit is None:
            self.pending_edit = label, self.snapshot()
            self.update_history_controls()

    def begin_art_edit(self, label):
        self.begin_edit(label)
        image = self.art().copy()
        if self.mode == "2D":
            self.p.actions[self.action][self.frame] = image
        else:
            layers = self.p.parts[self.part]
            previous = layers[self.layer]
            layers[self.layer] = PaintLayer(previous.name, image, previous.visible)

    def commit_edit(self):
        if self.pending_edit is None:
            return
        label, before = self.pending_edit
        self.pending_edit = None
        after = self.snapshot()
        if before[:-1] != after[:-1]:
            self.history.push(ProjectEdit(self, label, before, after))
        self.update_history_controls()

    def restore_edit(self, snapshot):
        actions, parts, geometry, scales, attachments, rest_pose, clips, holds, lengths, loops, rules, ground, selection = snapshot
        self.p.geometry = geometry.copy()
        self.engine.last_surface = None
        self.p.actions = {name: frames.copy() for name, frames in actions.items()}
        self.p.parts = {name: layers.copy() for name, layers in parts.items()}
        self.p.scales, self.p.attachments = scales.copy(), attachments.copy()
        self.p.rest_pose = rest_pose.copy()
        self.p.clips = {name: clip.copy() for name, clip in clips.items()}
        self.p.holds = {name: values.copy() for name, values in holds.items()}
        self.p.lengths, self.p.loops, self.p.rules = lengths.copy(), loops.copy(), rules.copy()
        self.p.ground = ground
        self.action, self.frame, self.part, self.layer, pose_mode, frame, mask = selection
        self.artwork.cancel()
        self.artwork.select(mask)
        if self.mode == "Skeletal":
            self.sync_scrubber_range(frame)
            self.pose_toggle.setChecked(pose_mode)
            self.pose = self.p.pose_at(self.action, frame)
            self.update_key_list()
            self.refresh_pose_controls()
        self.refresh()

    def update_history_controls(self):
        can_undo = self.history.canUndo() or self.pending_edit is not None
        can_redo = self.history.canRedo() and self.pending_edit is None
        self.undo_action.setEnabled(can_undo)
        self.redo_action.setEnabled(can_redo)
        self.undo_button.setEnabled(can_undo)
        self.redo_button.setEnabled(can_redo)
        self.setWindowModified(self.dirty)

    def undo_edit(self):
        if self.artwork.transform:
            self.artwork.cancel()
            return
        self.stop()
        self.canvas.bone_handle = None
        self.commit_edit()
        self.history.undo()

    def redo_edit(self):
        self.stop()
        self.canvas.bone_handle = None
        self.commit_edit()
        self.history.redo()

    def play(self):
        self.artwork.cancel()
        self.artwork.select(None)
        self.finish_stroke()
        self.commit_edit()
        self.playing = True
        self.started = time.monotonic()
        decorate_button(self.play_button, "square", "Stop", "Stop animation preview")
        if self.mode == "2D":
            decorate_button(self.frame_play, "square", "Stop", "Stop animation preview")
        self.timer.start()
        self.draw()

    def step_frame(self, delta):
        if self.playing:
            self.toggle()
        if self.mode == "2D":
            self.select_frame(self.frame + delta)
        else:
            self.scrubber.setValue(self.scrubber.value() + delta)

    def toggle(self):
        if self.playing:
            self.stop()
            if self.mode == "Skeletal":
                self.scrub(self.scrubber.value())
            self.draw()
        else:
            self.play()

    def desktop(self):
        if self.painter is not None:
            self.painter.close()
        self.hide()
        self.pet_action = self.p.rules["Idle"]
        self.pet_trigger = None
        self.pet.show()
        if self.typing_preview_enabled:
            self.pet.typing_preview.start()
        self.play()
        self.follow_activity()
        self.pet.start_motion()

    def edit(self):
        self.activity_timer.stop()
        self.pet.stop_motion()
        self.pet.typing_preview.stop()
        if self.companion is not None:
            self.companion.suspend()
            self.companion.hide()
        self.pet.hide()
        self.stop()
        self.show()
        self.raise_()
        self.refresh()

    def save(self, choose=False, *, separate=False):
        if self.artwork.transform:
            self.artwork.apply()
            if self.artwork.transform:
                return False
        self.finish_stroke()
        self.commit_edit()
        path = None if choose else self.path
        if not path:
            folder = library_folder()
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            name, _ = QFileDialog.getSaveFileName(self, tr("Save project"), str(folder), tr("Deskpet project (*.deskpet)"))
            if not name:
                return False
            path = Path(name)
            if not path.suffix:
                path = path.with_suffix(".deskpet")
        if separate and self.path and path.resolve() == self.path.resolve():
            QMessageBox.warning(self, tr("Save a copy"), tr("Choose a different filename to keep both versions."))
            return False
        try:
            expected = (self.saved_version[1] if self.saved_version and self.saved_version[0] == path
                        else revision(path))

            def check(destination):
                if revision(destination) != expected:
                    raise ProjectChanged

            self.saved_version = path, save_project(self.p, path, before_replace=check)
        except ProjectChanged:
            answer = QMessageBox.question(self, tr("Project changed on disk"),
                                          tr("The file changed outside this editor. Save your edits as a separate pet?"),
                                          QMessageBox.Save | QMessageBox.Cancel)
            if answer == QMessageBox.Save and not separate:
                return self.save(True, separate=True)
            return False
        except OSError as exc:
            QMessageBox.warning(self, tr("Save project"), tr(str(exc)))
            return False
        if self.companion is not None:
            if self.path is None or self.path == path:
                profile_for(self.companion_settings, path, self.companion.profile)
            else:
                self.release_companion()
        elif self.path == path:
            profile_for(self.companion_settings, path)
        self.path = path
        self.update_document_title()
        self.history.setClean()
        self.recovery.clear()
        self.draw()
        return True

    def autosave(self):
        if self.dirty:
            try:
                self.recovery.write(self.p, self.path)
            except OSError:
                self.statusBar().showMessage(tr("Could not write the recovery copy."), 5000)

    def leave(self):
        if not self.dirty:
            return True
        answer = QMessageBox.question(self, tr("Unsaved changes"), tr("Save your edits before continuing?"),
                                      QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        return answer == QMessageBox.Discard or (answer == QMessageBox.Save and self.save())

    def open(self):
        name, _ = QFileDialog.getOpenFileName(self, tr("Open project"), "", tr("Deskpet project (*.deskpet)"))
        if not name:
            return
        path = Path(name)
        try:
            source = path.read_bytes()
            project = load_project(self.mode, path, source=source)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            QMessageBox.warning(self, tr("Open project"), tr(str(exc)))
            return
        previous_version = self.saved_version
        if self.leave():
            # Save or Save As may have replaced the file we just validated.
            try:
                if self.saved_version != previous_version and path.resolve() == self.path.resolve():
                    source = path.read_bytes()
                    project = load_project(self.mode, path, source=source)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                QMessageBox.warning(self, tr("Open project"), tr(str(exc)))
                return
            self.reset_edit()
            self.release_companion()
            self.p, self.path = project, path
            self.update_document_title()
            self.saved_version = path, sha256(source).digest()
            self.recovery.clear()
            self.part = "Head"
            self.layer = self.p.preferred_layer(self.part)
            self.history.clear()
            self.action, self.frame = "Idle", 0
            if self.mode == "Skeletal":
                self.choose_motion("Idle")
                self.pose_toggle.setChecked(False)
            self.refresh()

    def closeEvent(self, event):
        if self.artwork.transform:
            self.artwork.apply()
            if self.artwork.transform:
                event.ignore()
                return
        self.finish_stroke()
        self.commit_edit()
        if not self.leave():
            event.ignore()
            return
        self.settings.setValue("main/timelineSide", self.timeline_layout.direction() == QBoxLayout.TopToBottom)
        self.save_workspace(self.settings, "main")
        if self.painter is not None and self.painter.isVisible():
            self.painter.save_workspace(self.settings, "paint")
        self.pet.typing_preview.stop()
        self.recovery_timer.stop()
        self.rig_timer.stop()
        self.recovery.clear()
        self.timer.stop()
        self.pet.stop_motion()
        if self.painter is not None:
            self.painter.hide()
        event.accept()
