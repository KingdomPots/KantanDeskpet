"""Shared action-to-state controls for both animation timelines."""
from localization import bind, tr, action_name
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from activity import PAUSED
from deskpet import DEFAULT_RULES
from movement import ICON_STATE


STATES = (
    ("Idle", "Awake", "awake"), ("Sleep", "Inactive", "inactive"),
    ("Wake up", "Input resumes", "resume"), ("Active", "Sustained typing", "typing"),
    (PAUSED, "Typing paused", "paused"), ("Carried", "Carried", "carried"),
    ("Falling", "Falling", "falling"), ("Landing", "Landing", "landing"),
    ("Walking", "Walking", "walking"), ("Hopping", "Hopping", "hopping"),
    ("Climbing", "Climbing", "climbing"), (ICON_STATE, ICON_STATE, "inspect"),
)


@lru_cache(maxsize=None)
def state_icon(symbol):
    # Keep the LogoMaker originals intact. Render dark details as cutouts.
    svg = (Path(__file__).parent / "icons" / "states" / f"{symbol}.svg").read_bytes()
    renderer = QSvgRenderer(svg.replace(b"#232939", b"#000000").replace(
        b"#83e6cd", b"#ffffff").replace(b"#fff2d4", b"#ffffff"))
    mask = QImage(72, 72, QImage.Format_RGB32)
    mask.fill(Qt.black)
    with QPainter(mask) as painter:
        renderer.render(painter)
    image = QImage(mask.size(), QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.white)
    image.setAlphaChannel(mask.convertToFormat(QImage.Format_Grayscale8))
    return QIcon(QPixmap.fromImage(image))


def fallback(trigger):
    return "Idle" if DEFAULT_RULES[trigger] is not None else None


class AssignmentMenu(QMenu):
    """Keep the list open for multiple assignments."""
    def mouseReleaseEvent(self, event):
        action = self.actionAt(event.pos())
        if action and action.isCheckable() and event.button() == Qt.LeftButton:
            action.trigger()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        action = self.activeAction()
        if action and action.isCheckable() and event.key() == Qt.Key_Space:
            action.trigger()
            return
        super().keyPressEvent(event)


class StatePicker(QPushButton):
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.setObjectName("statePicker")
        bind(self, "setAccessibleName", "Assigned states")
        menu = AssignmentMenu(self)
        menu.setToolTipsVisible(True)
        self.setMenu(menu)
        self.entries = {}
        for key, label, symbol in STATES:
            if key == "Carried":
                menu.addSeparator()
            entry = menu.addAction(state_icon(symbol), label)
            entry.setCheckable(True)
            entry.triggered.connect(lambda checked, k=key: self.assign(k, checked))
            self.entries[key] = entry
        menu.addSeparator()
        bind(menu.addAction("Manage all states…", studio.manage_states), "setText", "Manage all states…")

    def assign(self, key, checked):
        rules = self.studio.p.rules.copy()
        rules[key] = self.studio.action if checked else fallback(key)
        self.studio.assign_states(rules)

    def sync(self):
        assigned = []
        for key, label, symbol in STATES:
            label = tr(label)
            entry = self.entries[key]
            current = self.studio.p.rules[key]
            selected = current == self.studio.action
            entry.setChecked(selected)
            entry.setEnabled(not (selected and current == fallback(key)))
            other = action_name(current) if current else tr("Awake action" if key == PAUSED else "Current action")
            # On Windows a menu icon occupies the usual checkbox position.
            short = self.fontMetrics().elidedText(other, Qt.ElideMiddle, 210)
            value = tr("✓ Assigned") if selected else short.replace("&", "&&")
            entry.setText(f"{label}\t{value}")
            entry.setToolTip(other if not selected and short != other else "")
            if selected:
                assigned.append((label, symbol))
        if assigned:
            label, symbol = assigned[0]
            self.setIcon(state_icon(symbol))
            self.setText(label if len(assigned) == 1 else tr("States: {n}").format(n=len(assigned)))
        else:
            self.setIcon(QIcon())
            self.setText(tr("Assign states"))
        names = ", ".join(name for name, _ in assigned) or tr("None")
        self.setToolTip(tr("Assigned states: {names}").format(names=names))
        self.setAccessibleDescription(names)


class AssignmentDialog(QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.setWindowTitle(tr("Manage all states"))
        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        content = QWidget()
        form = QFormLayout(content)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setContentsMargins(0, 0, 6, 0)
        form.setVerticalSpacing(5)
        scroll.setWidget(content)
        layout.addWidget(scroll)
        self.boxes = {}
        for trigger, label, symbol in STATES:
            title = QWidget()
            row = QHBoxLayout(title)
            row.setContentsMargins(0, 0, 0, 0)
            badge = QLabel()
            badge.setPixmap(state_icon(symbol).pixmap(18, 18))
            row.addWidget(badge)
            row.addWidget(QLabel(tr(label)))
            box = QComboBox()
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumWidth(185)
            box.setAccessibleName(tr(label))
            if fallback(trigger) is None:
                box.addItem(tr("Use awake action" if trigger == PAUSED else "Use current action"), None)
            for action in studio.names():
                box.addItem(action_name(action), action)
                box.setItemData(box.count() - 1, action_name(action), Qt.ToolTipRole)
            box.setCurrentIndex(box.findData(studio.p.rules[trigger]))
            box.currentTextChanged.connect(box.setToolTip)
            box.setToolTip(box.currentText())
            self.boxes[trigger] = box
            form.addRow(title, box)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        scroll.setMinimumWidth(content.minimumSizeHint().width() + scroll.verticalScrollBar().sizeHint().width())
        self.resize(max(390, scroll.minimumWidth() + 24),
                    min(content.sizeHint().height() + 65, self.screen().availableGeometry().height() - 70))

    def rules(self):
        return {key: box.currentData() for key, box in self.boxes.items()}
