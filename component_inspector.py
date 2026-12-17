"""Selection-dependent controls for the skeletal workspace."""
from localization import bind, tr
from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtWidgets import (QCheckBox, QFormLayout, QHBoxLayout, QLabel, QScrollArea,
                               QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from deskpet import LIMBS, SIZE
from ui_icons import command_button as button, icon


class PropertyLabel(QLabel):
    """Scrub a numeric field in logical pixels, including outside the label."""

    def __init__(self, inspector, field, name):
        super().__init__()
        self.inspector = inspector
        self.field = field
        self.last_x = None
        self.setBuddy(field)
        self.setMinimumWidth(18)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setCursor(Qt.SizeHorCursor)
        bind(self, "setText", name)
        bind(self, "setToolTip", "Drag left or right to adjust. Hold Shift for finer control.")

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or not self.field.isEnabled():
            return super().mousePressEvent(event)
        self.last_x = event.globalPosition().x()
        self.dragging = False
        self.start = self.value = self.field.value()

    def mouseMoveEvent(self, event):
        if self.last_x is None:
            return
        x = event.globalPosition().x()
        delta = x - self.last_x
        if not self.dragging:
            if abs(delta) < 3:
                return
            self.dragging = True
            if self.inspector is not None:
                self.inspector.studio.start_property_drag(self.field)
                self.inspector.scrubbing = True
        self.last_x = x
        pixels = 8 if event.modifiers() & Qt.ShiftModifier else 2
        self.value = max(self.field.minimum(), min(self.field.maximum(),
                         self.value + delta * self.field.singleStep() / pixels))
        step = self.field.singleStep()
        self.field.setValue(round(self.value/step)*step)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.finish()

    def event(self, event):
        if event.type() in (QEvent.UngrabMouse, QEvent.Hide, QEvent.WindowDeactivate):
            self.finish()
        return super().event(event)

    def finish(self):
        if self.last_x is None:
            return
        self.last_x = None
        if self.inspector is not None and self.inspector.scrubbing:
            self.inspector.scrubbing = False
            self.inspector.studio.finish_property_drag(self.field, self.start)


class InspectorNumber(QSpinBox):
    def __init__(self, inspector, name, minimum, maximum, suffix="", *, caption=None):
        super().__init__()
        self.label = PropertyLabel(inspector, self, caption or name)
        bind(self, "setAccessibleName", name)
        self.setRange(minimum, maximum)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(68)
        bind(self, "setSuffix", suffix)
        self.setKeyboardTracking(False)
        self.setFocusPolicy(Qt.StrongFocus)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange:
            self.label.setEnabled(self.isEnabled())

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class ComponentInspector(QScrollArea):
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.scrubbing = False
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(218)
        content = QWidget()
        content.setObjectName("inspector")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(6)
        header = QHBoxLayout()
        self.preview = QLabel()
        self.preview.setFixedSize(38, 38)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setObjectName("componentPreview")
        header.addWidget(self.preview)
        text = QVBoxLayout()
        text.setSpacing(1)
        self.title = QLabel()
        self.title.setObjectName("componentName")
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setObjectName("viewStatus")
        text.addWidget(self.title)
        text.addWidget(self.details)
        header.addLayout(text, 1)
        self.resize_button = button("Resize canvas…", studio.resize_canvas, header, "resize-canvas", compact=True)
        layout.addLayout(header)
        self.edit = button("Edit artwork", studio.open_painter, layout, "brush")
        self.edit.setObjectName("primary")
        self.edit.setIcon(icon("brush", "#182d27"))
        self.scale = InspectorNumber(self, "Proportion", 60, 135, "%")
        self.scale.valueChanged.connect(studio.proportion)
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.form.addRow(self.scale.label, self.scale)
        layout.addLayout(self.form)
        self.move_joints = bind(QCheckBox(), "setText", "Move joints with body")
        layout.addWidget(self.move_joints)
        self.limb = QWidget()
        fields = QFormLayout(self.limb)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setVerticalSpacing(5)
        fields.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.anchor_title = QLabel()
        self.anchor_title.setObjectName("sectionTitle")
        fields.addRow(self.anchor_title)
        axes = QHBoxLayout()
        axes.setSpacing(4)
        fields.addRow(axes)
        self.x = InspectorNumber(self, "Attachment X", 0, SIZE-1, caption="X")
        self.y = InspectorNumber(self, "Attachment Y", 0, SIZE-1, caption="Y")
        for field in (self.x, self.y):
            axes.addWidget(field.label)
            axes.addWidget(field, 1)
            field.valueChanged.connect(studio.change_attachment)
        self.pose_title = QLabel()
        self.pose_title.setObjectName("sectionTitle")
        fields.addRow(self.pose_title)
        self.upper = InspectorNumber(self, "Upper bone angle", -150, 150, "°", caption="Upper bone")
        self.lower = InspectorNumber(self, "Lower bone angle", -150, 150, "°", caption="Lower bone")
        for field in (self.upper, self.lower):
            fields.addRow(field.label, field)
            field.valueChanged.connect(studio.change_pose)
        layout.addWidget(self.limb)
        self.reset = button("Reset component", studio.reset_component, layout, "rotate-ccw")
        layout.addStretch()
        self.setWidget(content)

    def sync(self, studio):
        part = studio.part
        layers = studio.p.parts[part]
        w, h = layers[0].image.size
        self.title.setText(tr(part))
        self.details.setText(tr("{w} × {h} px · Layers: {n}").format(w=w, h=h, n=len(layers)))
        thumb = studio.subjects.currentItem().icon().pixmap(96, 96)
        self.preview.setPixmap(thumb.scaled(34, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        limb = part in LIMBS
        self.limb.setVisible(limb)
        self.move_joints.setVisible(part == "Body")
        bind(self.scale.label, "setText", "Length" if limb else "Scale")
        bind(self.scale, "setAccessibleName", "Length" if limb else "Scale")
        bind(self.scale, "setToolTip", "Hair scale is relative to Head." if part == "Hair" else
             "Stretch artwork without changing its canvas.")
        bind(self.reset, "setText", "Reset limb pose" if limb and studio.pose_mode else "Reset component")
        with QSignalBlocker(self.scale):
            self.scale.setValue(round(studio.p.scales[part]*100))
        if limb:
            self.x.setEnabled(not studio.pose_mode)
            self.y.setEnabled(not studio.pose_mode)
            self.anchor_title.setText(tr("Shoulder" if part.endswith("arm") else "Hip"))
            self.pose_title.setText(tr("Animation pose" if studio.pose_mode else "Rest pose"))
            self.sync_anchor(studio.p.attachments[part])
            for field, value in zip((self.upper, self.lower), studio.current_pose()[part]):
                with QSignalBlocker(field):
                    field.setValue(round(value))

    def sync_anchor(self, point):
        for field, value in zip((self.x, self.y), point):
            with QSignalBlocker(field):
                field.setValue(value)
