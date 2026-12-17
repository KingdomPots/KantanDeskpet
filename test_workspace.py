import tempfile
from pathlib import Path
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt, QTimer
from PySide6.QtGui import QInputDevice, QMouseEvent, QPointingDevice, QTabletEvent
from PySide6.QtWidgets import QApplication, QFileDialog
from PySide6.QtTest import QSignalSpy, QTest
from unittest.mock import patch
from PIL import Image
from studio import Studio
from state_assignments import AssignmentDialog
from deskpet import A_POSE, ATTACHMENTS, Project, load_project

def check_paint_cursor(editor):
    canvas = editor.canvas if editor.mode == "2D" else editor.painter.canvas
    editor.set_tool("Brush")
    center = canvas.sheet().center()
    canvas.track_pointer(center)
    assert canvas.brush_preview() and canvas.cursor().shape() == Qt.BlankCursor
    editor.set_tool("Fill")
    assert not canvas.brush_preview() and canvas.cursor().shape() == Qt.ArrowCursor
    editor.set_tool("Eraser")
    assert canvas.brush_preview()
    canvas.track_pointer(None)
    assert canvas.cursor().shape() == Qt.ArrowCursor
    if editor.mode == "Skeletal":
        editor.canvas.track_pointer(editor.canvas.sheet().center())
        assert not editor.canvas.brush_preview()
        assert editor.canvas.cursor().shape() == Qt.ArrowCursor


def check_tablet(editor):
    pen = QPointingDevice("Test pen", 42, QInputDevice.DeviceType.Stylus,
                          QPointingDevice.PointerType.Pen, QInputDevice.Capability.Position,
                          1, 1)
    canvas = editor.canvas if editor.mode == "2D" else editor.painter.canvas
    sheet = canvas.sheet()
    editor.set_tool("Pencil")
    editor.size.setValue(1)
    editor.set_colour("#ee1234")
    # A right angle in local drawing space must survive batching and pen-up.
    corners = [(12, 12), (12, 30), (31, 30)]
    for kind, (x, y) in zip((QEvent.TabletPress, QEvent.TabletMove, QEvent.TabletRelease), corners):
        w, h = editor.art().size
        pos = sheet.topLeft() + QPointF((x+.5)*sheet.width()/w, (y+.5)*sheet.height()/h)
        button = Qt.NoButton if kind == QEvent.TabletMove else Qt.LeftButton
        buttons = Qt.NoButton if kind == QEvent.TabletRelease else Qt.LeftButton
        event = QTabletEvent(kind, pen, pos, pos, 0.7, 0, 0, 0, 0, 0,
                             Qt.NoModifier, button, buttons)
        QApplication.sendEvent(canvas, event)
        assert event.isAccepted()
    assert not editor.dragging and not editor.pending_points
    for pos in corners:
        assert editor.art().getpixel(pos) == (238, 18, 52, 255)
    editor.undo_edit()


def check_live_strokes(editor):
    editor.set_tool("Pencil")
    editor.size.setValue(1)
    editor.set_colour("#f02451")
    original = editor.art().copy()
    with (patch.object(editor.p, "render", wraps=editor.p.render) as render,
          patch.object(editor, "refresh", wraps=editor.refresh) as refresh):
        for y in (6, 8):
            editor.press(3, y)
            editor.queue_point(14, y)
            editor.flush_points()
            assert editor.art().getpixel((10, y)) == (240, 36, 81, 255)
            editor.release(16, y)
        render.assert_not_called()
        refresh.assert_not_called()
        if editor.mode == "Skeletal":
            assert QSignalSpy(editor.rig_timer.timeout).wait(1000)
            render.assert_called_once()
        else:
            assert editor.picture.toImage().pixelColor(10, 8).name() == "#f02451"
    editor.undo_edit()
    editor.undo_edit()
    assert editor.art() == original
    # A large patch after undo must not copy pixels from the previous canvas.
    editor.press(2, 2)
    editor.release(19, 19)
    assert editor.art().getpixel((14, 6)) == original.getpixel((14, 6))
    editor.undo_edit()


def check_edit_history(editor, folder):
    # Keyboard shortcuts run through the active editor, including both redo variants.
    window = editor if editor.mode == "2D" else editor.painter
    canvas = window.canvas
    window.activateWindow()
    canvas.setFocus()
    QApplication.processEvents()
    history = editor.history
    history.clear()
    editor.set_tool("Pencil")
    editor.set_colour("#ea2748")
    before = editor.art().tobytes()
    editor.press(10, 10)
    editor.queue_point(14, 13)
    editor.release(18, 16)
    painted = editor.art().tobytes()
    assert history.count() == 1 and painted != before
    QTest.keyClick(canvas, Qt.Key_Z, Qt.ControlModifier)
    assert editor.art().tobytes() == before and not editor.dirty
    QTest.keyClick(canvas, Qt.Key_Y, Qt.ControlModifier)
    assert editor.art().tobytes() == painted
    QTest.keyClick(canvas, Qt.Key_Z, Qt.ControlModifier)
    QTest.keyClick(canvas, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert editor.art().tobytes() == painted

    path = Path(folder)/"import.png"
    Image.new("RGBA", (4, 4), "#f2aa00").save(path)
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
        editor.import_art()
    assert editor.artwork.transform and editor.art().tobytes() == painted
    editor.artwork.transform.nudge(1, 1)
    editor.artwork.apply()
    imported = editor.art().tobytes()
    assert history.count() == 2 and imported != painted
    editor.undo_edit()
    assert editor.art().tobytes() == painted
    editor.redo_edit()
    assert editor.art().tobytes() == imported

    if editor.mode == "2D":
        editor.add_frame(True)
        assert editor.frame == 1 and len(editor.p.actions["Idle"]) == 2
        editor.select_subject("Wave")
        editor.undo_edit()
        assert editor.action == "Idle" and len(editor.p.actions["Idle"]) == 1
        editor.redo_edit()
        assert editor.frame == 1 and editor.art().tobytes() == imported
    else:
        editor.motion.setCurrentText("Active")
        editor.scrubber.setValue(9)
        editor.auto_key.setChecked(True)
        editor.select_subject("Right arm")
        before_drag = history.count()
        editor.canvas.bone_handle = ("Right arm", 1)
        editor.upper.setValue(-60)
        editor.upper.setValue(-90)
        editor.canvas.end_pointer(None)
        assert history.count() == before_drag+1
        assert editor.p.clips["Active"][9]["Right arm"][0] == -90
        editor.undo_edit()
        assert 9 not in editor.p.clips["Active"]
        editor.redo_edit()
        editor.delete_key()
        editor.undo_edit()
        assert editor.p.clips["Active"][9]["Right arm"][0] == -90
        editor.pose_toggle.setChecked(False)
        editor.select_subject("Head")
        editor.scale.setValue(120)
        assert editor.p.scales["Head"] == 1.2
        editor.undo_edit()
        assert editor.p.scales["Head"] == 1
        editor.scale.setValue(110)
        assert not history.canRedo()


def check_property_drags(editor):
    inspector = editor.inspector
    editor.select_subject("Left leg")
    for field in (inspector.scale, inspector.x, inspector.y, inspector.upper, inspector.lower):
        label = field.label
        assert label.buddy() == field and label.cursor().shape() == Qt.SizeHorCursor
        assert "Shift" in label.toolTip()
        start = label.rect().center()
        value, index = field.value(), editor.history.index()
        QTest.mouseClick(label, Qt.LeftButton)
        assert field.value() == value and editor.history.index() == index
        QTest.mousePress(label, Qt.LeftButton, pos=start)
        for offset in (8, 16):
            QTest.mouseMove(label, start + QPoint(offset, 0))
            assert field.value() == value + offset // 2
            assert editor.history.index() == index
        QTest.mouseRelease(label, Qt.LeftButton, pos=start + QPoint(16, 0))
        assert not inspector.scrubbing and editor.history.index() == index + 1
        editor.undo_edit()
        assert field.value() == value
    editor.select_subject("Head")
    label = inspector.scale.label
    start = label.rect().center()
    QTest.mousePress(label, Qt.LeftButton, pos=start)
    pos = start + QPoint(16, 0)
    QApplication.sendEvent(label, QMouseEvent(QEvent.MouseMove, QPointF(pos), QPointF(label.mapToGlobal(pos)),
                                             Qt.NoButton, Qt.LeftButton, Qt.ShiftModifier))
    assert editor.p.scales["Head"] == 1.02
    QTest.mouseMove(label, start + QPoint(200, 0))
    assert editor.p.scales["Head"] == 1.35
    QTest.mouseMove(label, start + QPoint(194, 0))
    assert editor.p.scales["Head"] == 1.32
    QApplication.sendEvent(label, QEvent(QEvent.UngrabMouse))
    QTest.mouseRelease(label, Qt.LeftButton, pos=start)
    assert not inspector.scrubbing and editor.pending_edit is None
    editor.undo_edit()
    assert editor.p.scales["Head"] == 1
    editor.select_subject("Left leg")
    editor.pose_toggle.setChecked(True)
    assert not inspector.x.label.isEnabled() and not inspector.y.label.isEnabled()
    editor.auto_key.setChecked(True)
    before = editor.p.clips[editor.action].copy()
    label = inspector.upper.label
    start = label.rect().center()
    QTest.mousePress(label, Qt.LeftButton, pos=start)
    QTest.mouseMove(label, start - QPoint(14, 0))
    assert editor.p.clips[editor.action] == before
    QTest.mouseRelease(label, Qt.LeftButton, pos=start - QPoint(14, 0))
    assert editor.p.clips[editor.action] != before
    editor.undo_edit()
    assert editor.p.clips[editor.action] == before
    editor.auto_key.setChecked(False)
    editor.pose_toggle.setChecked(False)


def check_sizing(editor):
    from canvas_resize import ResizeDialog
    controls = editor.inspector
    for name in editor.p.parts:
        editor.select_subject(name)
        original = editor.art().tobytes()
        controls.scale.setValue(115)
        assert editor.p.scales[name] == 1.15 and editor.art().tobytes() == original
        editor.undo_edit()
        assert editor.p.scales[name] == 1
    editor.select_subject("Body")
    controls.move_joints.setChecked(True)
    controls.scale.setValue(120)
    assert editor.p.attachments != ATTACHMENTS
    editor.undo_edit()
    assert editor.p.attachments == ATTACHMENTS
    controls.move_joints.setChecked(False)
    editor.select_subject("Left leg")
    editor.painter.add_layer()
    editor.pose_toggle.setChecked(True)
    editor.auto_key.setChecked(True)
    original = editor.snapshot()
    clips = {name: keys.copy() for name, keys in editor.p.clips.items()}
    dialog = ResizeDialog(editor)
    dialog.h.setValue(12)
    assert not dialog.apply.isEnabled() and dialog.message.text()
    dialog.h.setValue(512)
    assert dialog.apply.isEnabled() and "frame" in dialog.message.text()
    dialog.reject()
    assert editor.snapshot() == original
    def open_resize(button):
        # A nested dialog.exec() would block the caller. Bound that regression
        # so a failing test reports an assertion instead of hanging the suite.
        watchdog = QTimer()
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(lambda: QApplication.activeModalWidget().reject())
        watchdog.start(2000)
        button.click()
        watchdog.stop()
        dialog = editor.resize_dialog
        assert dialog is not None and dialog is QApplication.activeModalWidget()
        return dialog

    index = editor.history.index()
    for close in ("escape", "title", "cancel"):
        dialog = open_resize(controls.resize_button)
        editor.resize_canvas()
        assert editor.resize_dialog is dialog
        dialog.accept()
        assert dialog.isVisible() and not dialog.apply.isEnabled()
        dialog.h.setValue(12)
        dialog.accept()
        assert dialog.isVisible() and not dialog.apply.isEnabled()
        dialog.h.setValue(79)
        if close == "escape":
            QTest.keyClick(dialog, Qt.Key_Escape)
        elif close == "title":
            dialog.close()
        else:
            dialog.reject()
        assert editor.resize_dialog is None and editor.snapshot() == original
    dialog = open_resize(controls.resize_button)
    dialog.h.setValue(79)
    dialog.advanced.setChecked(True)
    dialog.bend.setValue(30.5)
    dialog.posed.click()
    for height in (20, 74, 300, 512, 79):
        dialog.h.setValue(height)
    assert dialog.bend.value() == 30.5
    dialog.apply.click()
    assert editor.resize_dialog is None
    assert editor.history.index() == index+1 and editor.layer == 1
    assert editor.p.geometry["Left leg"] == (24, 79, 12, 0, 30.5)
    assert editor.p.clips == clips
    editor.undo_edit()
    assert editor.art().size == (24, 67)
    editor.redo_edit()
    assert editor.art().size == (24, 79)
    editor.open_painter()
    dialog = open_resize(editor.painter.resize_button)
    dialog.h.setValue(90)
    assert dialog.bend.value() == 30.5
    dialog.reject()
    assert editor.art().size == (24, 79)
    editor.set_tool("Pencil")
    editor.press(12, 75)
    editor.release(12, 75)
    assert editor.art().getpixel((12, 75))[3]
    editor.painter.close()
    editor.undo_edit()
    editor.undo_edit()
    editor.undo_edit()
    editor.auto_key.setChecked(False)
    editor.pose_toggle.setChecked(False)
    assert len(editor.p.parts["Left leg"]) == 1


def check_inspector(editor):
    inspector = editor.inspector
    sheet = editor.canvas.sheet()
    for y, name in [(125, "Body"), (60, "Head")]:
        point = sheet.topLeft() + QPointF(120, y) * (sheet.width()/240)
        QTest.mouseClick(editor.canvas, Qt.LeftButton, pos=point.toPoint())
        assert editor.part == inspector.title.text() == editor.subjects.currentItem().text() == name
        assert inspector.scale.isVisible()
        assert not inspector.limb.isVisible()
    editor.select_subject("Left leg")
    assert inspector.limb.isVisible() and inspector.anchor_title.text() == "Hip"
    x, y = ATTACHMENTS["Left leg"]
    inspector.x.setValue(x + 3)
    assert editor.p.attachments["Left leg"] == (x + 3, y)
    inspector.reset.click()
    assert editor.p.attachments == ATTACHMENTS
    editor.undo_edit()
    assert inspector.x.value() == x + 3
    editor.undo_edit()
    assert inspector.x.value() == x
    editor.pose_toggle.setChecked(True)
    assert not inspector.x.isEnabled() and inspector.upper.isEnabled()
    editor.pose_toggle.setChecked(False)
    editor.select_subject("Head")
    inspector.edit.click()
    assert editor.painter.isVisible() and editor.part == "Head"


def check_rest_pose(editor, folder):
    editor.painter.close()
    editor.pose_toggle.setChecked(False)
    assert editor.p.rest_pose == A_POSE
    root, elbow, tip = editor.p.joints("Right arm", editor.p.rest_pose["Right arm"])
    assert root[0] < elbow[0] < tip[0] and root[1] < elbow[1] < tip[1]
    sheet = editor.canvas.sheet()
    def point(x, y):
        return (sheet.topLeft() + QPointF(x, y)*(sheet.width()/240)).toPoint()
    QTest.mousePress(editor.canvas, Qt.LeftButton, pos=point(*elbow))
    assert editor.canvas.bone_handle == ("Right arm", 1)
    assert editor.inspector.title.text() == "Right arm"
    destination = point(root[0]+20, root[1]+20)
    QTest.mouseMove(editor.canvas, destination)
    QTest.mouseRelease(editor.canvas, Qt.LeftButton, pos=destination)
    custom = editor.p.rest_pose.copy()
    assert abs(custom["Right arm"][0] + 45) <= 1
    path = Path(folder)/"rest-pose.deskpet"
    editor.path = path
    assert editor.save() and load_project("Skeletal", path).rest_pose == custom
    QTest.mousePress(editor.canvas, Qt.LeftButton, pos=point(*root))
    moved_root = point(root[0]-8, root[1]+8)
    QTest.mouseMove(editor.canvas, moved_root)
    QTest.mouseRelease(editor.canvas, Qt.LeftButton, pos=moved_root)
    editor.scale.setValue(125)
    attachments = editor.p.attachments.copy()
    scales = editor.p.scales.copy()
    assert attachments != ATTACHMENTS and scales["Right arm"] == 1.25

    editor.motion.setCurrentText("Active")
    editor.scrubber.setValue(7)
    editor.auto_key.setChecked(True)
    clips = {name: keys.copy() for name, keys in editor.p.clips.items()}
    QTest.mouseClick(editor.reset_rig_button, Qt.LeftButton)
    assert not editor.pose_mode and editor.p.rest_pose == A_POSE
    assert editor.p.attachments == ATTACHMENTS
    assert all(scale == 1 for scale in editor.p.scales.values())
    assert editor.scale.value() == 100 and editor.p.clips == clips
    default = Project("Skeletal")
    for name, angles in A_POSE.items():
        assert editor.p.joints(name, angles) == default.joints(name, angles)
    editor.undo_edit()
    assert editor.p.rest_pose == custom
    assert editor.p.attachments == attachments and editor.p.scales == scales
    editor.redo_edit()
    assert editor.p.rest_pose == A_POSE and editor.p.attachments == ATTACHMENTS
    editor.pose_toggle.setChecked(True)
    editor.reset_frame_pose()
    assert editor.p.clips["Active"][7] == A_POSE
    editor.undo_edit()
    assert 7 not in editor.p.clips["Active"]
    editor.pose_toggle.setChecked(False)


def check_component_workspace(editor, folder):
    editor.painter.close()
    assert [editor.subjects.item(i).text() for i in range(editor.subjects.count())] == [
        "Hair", "Head", "Right arm", "Left arm", "Body", "Right leg", "Left leg"
    ]
    index = next(i for i in range(editor.subjects.count())
                 if editor.subjects.item(i).text() == "Right arm")
    item = editor.subjects.item(index)
    point = editor.subjects.visualItemRect(item).center()
    QTest.mouseClick(editor.subjects.viewport(), Qt.LeftButton, pos=point)
    QTest.mouseDClick(editor.subjects.viewport(), Qt.LeftButton, pos=point)
    assert editor.painter.isVisible() and editor.part == "Right arm"
    assert not any(panel.objectName() == "Paint tools" for panel in editor.panels)

    base = editor.art().tobytes()
    editor.painter.add_layer()
    editor.set_tool("Pencil")
    editor.set_colour("#ee1234")
    editor.press(12, 10)
    editor.release(12, 10)
    assert editor.p.parts["Right arm"][0].image.tobytes() == base
    assert editor.p.component("Right arm").getpixel((12, 10)) == (238, 18, 52, 255)
    # The canvas still contains the new layer. A same-size layer switch must
    # upload the base instead of copying the preceding stroke into its patch.
    editor.painter.layers.setCurrentRow(1)
    original_pixel = editor.art().getpixel((12, 10))
    editor.press(2, 2)
    editor.release(20, 24)
    assert editor.art().getpixel((12, 10)) == original_pixel
    editor.undo_edit()
    editor.painter.layers.setCurrentRow(0)
    editor.painter.layers.item(0).setCheckState(Qt.Unchecked)
    assert editor.p.component("Right arm").tobytes() == base
    editor.select_subject("Body")
    editor.select_subject("Right arm")
    assert editor.layer == 0 and editor.painter.layers.currentRow() == 1
    editor.undo_edit()
    assert editor.p.component("Right arm").getpixel((12, 10)) == (238, 18, 52, 255)
    editor.painter.move_layer(-1)
    assert editor.p.parts["Right arm"][1].name == "Base"
    editor.undo_edit()
    editor.painter.close()

    editor.pose_toggle.setChecked(False)
    sheet = editor.canvas.sheet()
    root = editor.p.attachments["Right arm"]
    def canvas_point(x, y):
        return (sheet.topLeft() + QPointF(x, y)*(sheet.width()/240)).toPoint()
    QTest.mousePress(editor.canvas, Qt.LeftButton, pos=canvas_point(*root))
    assert editor.canvas.bone_handle == ("Right arm", 0)
    new_root = (root[0]-5, root[1]+5)
    QTest.mouseMove(editor.canvas, canvas_point(*new_root))
    QTest.mouseRelease(editor.canvas, Qt.LeftButton, pos=canvas_point(*new_root))
    assert editor.p.joints("Right arm",(0,0))[0] == new_root
    assert editor.p.box("Right arm")[1] == new_root[1]
    editor.undo_edit()
    assert editor.p.attachments["Right arm"] == root
    editor.redo_edit()
    editor.path = Path(folder)/"layered.deskpet"
    assert editor.save()
    reopened = load_project("Skeletal", editor.path)
    assert reopened.attachments["Right arm"] == new_root
    assert len(reopened.parts["Right arm"]) == 2
    assert reopened.component("Right arm").tobytes() == editor.p.component("Right arm").tobytes()


def check_timeline_and_states(editor):
    panels = {panel.windowTitle(): panel for panel in editor.panels}
    assert not ({"Actions", "States", "State rules", "Limb controllers", "Rig controls"} & panels.keys())
    entries = editor.state_picker.entries
    assert len(entries) == 12 and entries.keys() == editor.p.rules.keys()
    assert all(entry.isCheckable() and not entry.icon().isNull() for entry in entries.values())
    flat = editor.mode == "2D"
    timeline = panels["Timeline" if flat else "Animation timeline"]
    strip = editor.timeline if flat else editor.scrubber
    for control in (editor.motion, editor.state_picker, editor.loop_action, editor.rename_button, editor.remove_action_button):
        assert timeline.isAncestorOf(control)
        assert control.mapTo(timeline, control.rect().topRight()).x() < strip.mapTo(timeline, strip.rect().topLeft()).x()
    editor.motion.setCurrentText("Wave")
    assert editor.action == "Wave" and editor.rename_button.isEnabled()
    before = editor.p.rules.copy()
    editor.play()
    menu = editor.state_picker.menu()
    menu.popup(editor.pos())
    QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(entries["Falling"]).center())
    assert menu.isVisible() and "Assigned" in entries["Falling"].text()
    assert not editor.playing and "Playing" not in editor.statusBar().currentMessage()
    menu.setActiveAction(entries["Sleep"])
    QTest.keyClick(menu, Qt.Key_Space)
    assert menu.isVisible()
    menu.hide()
    assert editor.p.rules["Falling"] == editor.p.rules["Sleep"] == "Wave"
    assert entries["Falling"].isChecked() and entries["Sleep"].isChecked()
    entries["Sleep"].trigger()
    assert editor.p.rules["Sleep"] == "Idle"
    entries["Falling"].trigger()
    assert editor.p.rules["Falling"] is None
    for _ in range(4):
        editor.undo_edit()
    assert editor.p.rules == before
    dialog = AssignmentDialog(editor)
    assert dialog.rules() == before
    dialog.boxes["Walking"].setCurrentText("Wave")
    dialog.boxes["Hopping"].setCurrentText("Wave")
    editor.assign_states(dialog.rules())
    assert entries["Walking"].isChecked() and entries["Hopping"].isChecked()
    editor.undo_edit()
    assert editor.p.rules == before
    dialog.deleteLater()
    editor.motion.setCurrentText("Idle")
    assert editor.action == "Idle" and not editor.remove_action_button.isEnabled()
    assert entries["Idle"].isChecked() and not entries["Idle"].isEnabled()


def check_drawing_timeline(editor):
    editor.motion.setCurrentText("Wave")
    editor.frame_hold.setValue(3)
    assert editor.timeline.item(0).data(Qt.UserRole) == "600 ms"
    assert not editor.prev_frame.isEnabled()
    editor.next_frame.click()
    assert editor.frame == 1 and editor.frame_hold.value() == 1
    assert not editor.next_frame.isEnabled()
    editor.prev_frame.click()
    assert editor.frame == 0 and editor.frame_hold.value() == 3
    editor.loop_action.setChecked(False)
    history = editor.history.index()
    with patch("studio.time.monotonic", return_value=10) as clock:
        editor.frame_play.click()
        for elapsed, frame in [(0.55, 0), (0.65, 1), (0.85, 1)]:
            clock.return_value = 10 + elapsed
            editor.draw()
            assert editor.timeline.currentRow() == editor.frame == frame
            assert editor.frame_hold.value() == editor.p.holds["Wave"][frame]
        assert not editor.playing and not editor.timer.isActive()
    assert editor.history.index() == history
    editor.undo_edit()
    editor.undo_edit()
    editor.frame_play.click()
    assert editor.playing
    QTest.mouseClick(editor.timeline.viewport(), Qt.LeftButton,
                     pos=editor.timeline.visualItemRect(editor.timeline.currentItem()).center())
    assert not editor.playing and editor.frame == 0
    for _ in range(12):
        editor.add_frame(True)
    QApplication.processEvents()
    assert editor.timeline.horizontalScrollBar().value() > 0
    assert editor.timeline.viewport().rect().intersects(editor.timeline.visualItemRect(editor.timeline.currentItem()))
    for _ in range(12):
        editor.undo_edit()


def check_action_workflow(editor, folder):
    from activity import PAUSED
    check_timeline_and_states(editor)
    if editor.mode == "2D":
        check_drawing_timeline(editor)
    editor.select_action("Active")
    editor.create_action("Typing loop", "Active")
    if editor.mode == "2D":
        editor.frame_hold.setValue(3)
        assert editor.p.holds["Active"][0] == 1
        assert editor.p.duration("Typing loop") == 0.8
    else:
        editor.clip_length.setValue(42)
        assert editor.scrubber.maximum() == 41
        editor.scrubber.setValue(35)
        editor.set_key()
        assert 35 in editor.p.clips["Typing loop"] and 35 not in editor.p.clips["Active"]
        assert editor.clip_length.minimum() == 36
    editor.loop_action.setChecked(False)
    editor.state_picker.entries["Active"].trigger()
    editor.motion.setCurrentText("Wave")
    editor.state_picker.entries[PAUSED].trigger()
    editor.motion.setCurrentText("Typing loop")
    editor.path = Path(folder)/f"{editor.mode}-actions.deskpet"
    assert editor.save()
    restored = load_project(editor.mode, editor.path)
    assert restored.rules == editor.p.rules and not restored.loops["Typing loop"]
    assert restored.duration("Typing loop") == editor.p.duration("Typing loop")
    assert restored.animations["Typing loop"] == editor.p.animations["Typing loop"]
    editor.input.poll = lambda: (20, 0)
    with patch("studio.time.monotonic", return_value=100):
        editor.desktop()
    assert editor.pet_action == "Sleep"
    wake_duration = editor.p.duration(editor.p.rules["Wake up"])
    for now, presses, expected in (
        (101, 3, "Wake up"),
        (101 + wake_duration/2, 3, "Wake up"),
        (101 + wake_duration + 0.01, 3, "Typing loop"),
        (104 + wake_duration, 0, "Wave"),
        (105 + wake_duration + editor.p.duration("Wave"), 0, "Idle"),
    ):
        editor.input.poll = lambda count=presses: (0, count)
        with patch("studio.time.monotonic", return_value=now):
            editor.poll_activity()
        assert editor.pet_action == expected, (now, expected, editor.pet_action)
    editor.edit()


def check_docks(window):
    defaults = [window.dockWidgetArea(panel) for panel in window.panels]
    for panel in window.panels:
        assert panel.allowedAreas() == Qt.AllDockWidgetAreas
        panel.float_button.click()
        assert panel.isFloating()
        panel.move(-40000, -40000)
        window._recover_offscreen_floats()
        assert any(screen.availableGeometry().intersects(panel.frameGeometry()) for screen in app.screens())
        panel.pin.click()
        assert not panel.isFloating() and not panel.float_button.isEnabled()
        panel.pin.click()
        panel.close_button.click()
        assert panel.isHidden()
        panel.toggleViewAction().trigger()
        assert not panel.isHidden()
    first, second = window.panels[:2]
    window.tabifyDockWidget(first, second)
    assert second in window.tabifiedDockWidgets(first)
    window.reset_layout()
    app.processEvents()
    assert [window.dockWidgetArea(panel) for panel in window.panels] == defaults
    assert not window.tabifiedDockWidgets(first)


app = QApplication(["Kantan Deskpet tests"])
with tempfile.TemporaryDirectory() as folder:
    for mode in ("2D", "Skeletal"):
        settings = QSettings(str(Path(folder)/(mode+".ini")), QSettings.IniFormat)
        editor = Studio(mode, settings)
        editor.show()
        app.processEvents()
        assert not editor.dirty
        if mode == "Skeletal":
            check_property_drags(editor)
            check_sizing(editor)
            check_inspector(editor)
            app.processEvents()
            check_docks(editor.painter)
            editor.painter.addDockWidget(Qt.BottomDockWidgetArea, editor.painter.panels[0])
            app.processEvents()
        check_paint_cursor(editor)
        check_tablet(editor)
        check_live_strokes(editor)
        for tool in ("Brush", "Pencil", "Fill", "Eraser"):
            editor.set_tool(tool)
            before = editor.art().tobytes()
            x, y = (120, 120) if mode == "2D" else (38, 38)
            editor.press(x, y)
            if editor.dragging:
                editor.queue_point(x+3, y+1)
                editor.release(x+7, y+2)
            assert editor.art().tobytes() != before, tool
            editor.undo_edit()
            assert editor.art().tobytes() == before
        editor.set_tool("Eyedropper")
        editor.press(x, y)
        assert editor.tool == "Brush"
        check_edit_history(editor, folder)
        if mode == "Skeletal":
            check_rest_pose(editor, folder)
            check_component_workspace(editor, folder)
        check_action_workflow(editor, folder)
        editor.set_ground((123, 201))
        editor.set_animation_value("Assign state action", editor.p.rules, "Landing", "Wave")
        editor.path = Path(folder)/(mode+".deskpet")
        assert editor.save() and not editor.dirty
        editor.undo_edit()
        assert editor.dirty
        editor.redo_edit()
        assert not editor.dirty
        reopened = load_project(None, editor.path)
        assert reopened.mode == mode
        assert reopened.ground == (123, 201) and reopened.rules["Landing"] == "Wave"
        if mode == "2D":
            assert reopened.actions["Idle"][0].tobytes() == editor.p.actions["Idle"][0].tobytes()
        else:
            for component, layers in editor.p.parts.items():
                assert [layer.image.tobytes() for layer in reopened.parts[component]] == [
                    layer.image.tobytes() for layer in layers
                ]
        editor.desktop()
        app.processEvents()
        assert editor.pet.isVisible() and not editor.isVisible()
        editor.edit()
        check_docks(editor)
        dock = editor.panels[0]
        editor.addDockWidget(Qt.LeftDockWidgetArea, editor.timeline_dock)
        editor.addDockWidget(Qt.RightDockWidgetArea, dock)
        dock.pin.click()
        app.processEvents()
        side_width = editor.timeline_dock.width()
        editor.close()
        restored = Studio(mode, settings)
        restored.show()
        app.processEvents()
        assert restored.dockWidgetArea(restored.timeline_dock) == Qt.LeftDockWidgetArea
        assert restored.timeline_dock.width() <= side_width + 10
        if mode == "Skeletal":
            assert restored.painter.dockWidgetArea(restored.painter.panels[0]) == Qt.BottomDockWidgetArea
        assert restored.panels[0].pin.isChecked()
        assert restored.dockWidgetArea(restored.panels[0]) == Qt.RightDockWidgetArea
        restored.reset_layout()
        app.processEvents()
        assert restored.dockWidgetArea(restored.timeline_dock) == Qt.BottomDockWidgetArea
        assert restored.timeline_dock.height() < 220
        restored.close()
        print(mode, "painting, undo, project, desktop, docking and persistence passed")
