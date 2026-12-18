"""Run directly with Qt offscreen. Never write the user's language preference."""
import tempfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QLabel
from about import show_about
from localization import LANGUAGES, initialize, product_name, tr
from pet_library import PetLibrary
from studio import Studio, STYLE
from companion import Companion


def check_window(app, window, mode):
    window.show()
    app.processEvents()
    window.create_action("Brush", "Idle")
    window.motion.setCurrentIndex(window.motion.findData("Wave"))
    if mode == "Skeletal":
        window.select_subject("Right arm")
        window.open_painter()
    window.panels[0].pin.click()
    before = (window.p.rules.copy(), window.history.index(), window.action, window.part, window.frame)
    for code, (_, brand) in LANGUAGES.items():
        initialize(code)
        app.processEvents()
        assert product_name() == brand and brand in window.windowTitle()
        assert window.motion.currentData() == "Wave" and window.motion.currentText() == tr("Wave")
        assert window.motion.itemText(window.motion.findData("Brush")) == "Brush"
        assert window.tool_buttons["Brush"].toolTip() == tr("Brush (B)")
        assert window.play_button.toolTip() == tr("Preview the selected action")
        assert window.panels[0].pin.isChecked()
        assert window.panels[0].pin.toolTip() == tr("Unpin panel")
        assert window.panels[0].windowTitle() == tr(window.panels[0].objectName())
        assert (window.p.rules, window.history.index(), window.action, window.part, window.frame) == before
        if mode == "Skeletal":
            assert window.inspector.title.text() == tr("Right arm")
            assert window.inspector.edit.text() == tr("Edit artwork")
            assert window.inspector.scale.label.text() == tr("Length")
            assert window.inspector.upper.label.text() == tr("Upper bone")
            assert window.inspector.x.label.toolTip() == tr("Drag left or right to adjust. Hold Shift for finer control.")
            assert window.painter.isVisible() and tr("Paint") in window.painter.windowTitle()
        if code != "en":
            assert tr("Play") != "Play" and tr("Brush (B)") != "Brush (B)"
        menu = window.pet.build_menu()
        assert tr("About") in [a.text() for a in menu.actions()]
        menu.deleteLater()
    initialize("en")
    window.history.setClean()
    window.close()
    window.deleteLater()
    app.processEvents()


def test_all_languages():
    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        settings = QSettings(str(Path(tmp) / "test.ini"), QSettings.IniFormat)
        with patch("pet_library.library_folder", return_value=Path(tmp)), patch("pet_library.recovery_files", return_value=[]):
            library = PetLibrary(STYLE)
        companion = Companion(library, settings)
        companion.message.setText("custom 手")
        for code in LANGUAGES:
            initialize(code)
            assert product_name() in library.windowTitle()
            assert companion.message.text() == "custom 手"
            assert companion.read_button.toolTip() == tr("Read reply")
            assert companion.tabs.tabText(1) == tr("Settings")
            labels = []
            def inspect():
                dialog = app.activeModalWidget()
                if isinstance(dialog, QDialog):
                    labels.extend(w.text() for w in dialog.findChildren(QLabel))
                    dialog.reject()
            QTimer.singleShot(0, inspect)
            show_about(library)
            assert all(any(text in line for line in labels) for text in ("0.2", "Kingdom Pots", "Сосиска", "Codex", product_name()))
        initialize("en")
        for mode in ("2D", "Skeletal"):
            check_window(app, Studio(mode, settings), mode)
    print("All languages, About, tooltips, actions, selection, history and docks passed")


if __name__ == "__main__":
    test_all_languages()
