"""Shared language, help and software credits for Deskpet windows."""
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QLabel,
                               QMessageBox, QTextBrowser, QVBoxLayout)
from app_metadata import CO_DEVELOPER, PRODUCER, VERSION
from localization import (LANGUAGES, bind, on_language_change, preference,
                          product_name, set_language, tr)


def language_combo(parent):
    combo = QComboBox(parent)
    bind(combo, "setAccessibleName", "Language")
    combo.addItem("", "system")
    for key, (name, _) in LANGUAGES.items():
        combo.addItem(name, key)

    def sync():
        with QSignalBlocker(combo):
            combo.setItemText(0, tr("System default"))
            combo.setCurrentIndex(combo.findData(preference()))

    sync()
    on_language_change(combo, sync)
    combo.activated.connect(lambda i: set_language(combo.itemData(i)))
    return combo


def add_language_menu(parent):
    menu = bind(parent.addMenu("Language"), "setTitle", "Language")
    group = QActionGroup(menu)
    for code, name in [("system", "System default")] + [(k, v[0]) for k, v in LANGUAGES.items()]:
        option = menu.addAction(name)
        if code == "system":
            bind(option, "setText", name)
        option.setCheckable(True)
        option.setData(code)
        group.addAction(option)
    def sync():
        for action in group.actions():
            action.setChecked(action.data() == preference())
    sync()
    on_language_change(menu, sync)
    group.triggered.connect(lambda action: set_language(action.data()))


def show_notices(parent):
    root = Path(__file__).parent
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("Third-party notices"))
    dialog.resize(640, 480)
    layout = QVBoxLayout(dialog)
    choices = QComboBox()
    browser = QTextBrowser()
    paths = [root / "icons/lucide/LICENSE"]
    paths += sorted(p for p in (root / "notices").rglob("*") if p.is_file())
    for path in paths:
        if path.is_file():
            choices.addItem(str(path.relative_to(root)), str(path))
    def display():
        if choices.currentData():
            browser.setPlainText(Path(choices.currentData()).read_text("utf-8-sig", errors="replace"))
    choices.currentIndexChanged.connect(display)
    display()
    layout.addWidget(choices)
    layout.addWidget(browser)
    links = QLabel('<a style="color:#9cdac5" href="https://doc.qt.io/qtforpython-6/licenses.html">Qt for Python</a> · '
                   '<a style="color:#9cdac5" href="https://doc.qt.io/qt-6/qtwebengine-licensing.html">Qt WebEngine</a>')
    links.setOpenExternalLinks(True)
    layout.addWidget(links)
    close = QDialogButtonBox(QDialogButtonBox.Close)
    close.rejected.connect(dialog.reject)
    layout.addWidget(close)
    dialog.exec()
    dialog.deleteLater()


def show_about(parent):
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("About") + " · " + product_name())
    dialog.setMinimumWidth(430)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(12)
    title = QLabel(product_name() + "  ·  " + tr("Version {version}").format(version=VERSION))
    title.setStyleSheet("font-size:16pt; font-weight:600; color:#9cdac5")
    layout.addWidget(title)
    for line in (
        tr("Draw, rig and animate interactive desktop pets with frame-by-frame or skeletal animation."),
        tr("Produced by {producer}").format(producer=PRODUCER),
        tr("Co-developer") + "  ·  " + CO_DEVELOPER,
        tr("AI-assisted development") + "  ·  Codex",
        tr("Application and interface") + "  ·  Python, Qt 6 / PySide6",
        tr("Painting") + "  ·  KantanPainter, JavaScript, Qt WebEngine",
        tr("Image processing") + "  ·  Pillow, NumPy",
        tr("Interface icons") + "  ·  Kantan LogoMaker, Lucide",
        tr("Windows integration") + "  ·  comtypes",
        tr("Packaging") + "  ·  PyInstaller, Inno Setup",
    ):
        label = QLabel(line)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(label)
    buttons = QDialogButtonBox(QDialogButtonBox.Close)
    buttons.rejected.connect(dialog.reject)
    more = buttons.addButton(tr("Third-party notices"), QDialogButtonBox.ActionRole)
    more.clicked.connect(lambda: show_notices(dialog))
    layout.addWidget(buttons)
    dialog.exec()
    dialog.deleteLater()


def add_help_menu(window):
    menu = bind(window.menuBar().addMenu("Help"), "setTitle", "Help")

    def shortcuts():
        keys = [("Brush", "B"), ("Pencil", "P"), ("Eraser", "E"), ("Fill", "G"),
                ("Eyedropper", "I"), ("Undo", "Ctrl+Z"), ("Redo", "Ctrl+Y"),
                ("Save", "Ctrl+S"), ("Import art", "Ctrl+I"), ("Export art", "Ctrl+Shift+E"),
                ("Move", "V"), ("Rectangular marquee", "M"), ("Lasso", "L"),
                ("Free Transform", "Ctrl+T"), ("Apply / Cancel transform", "Enter / Esc"),
                ("Select all / Deselect", "Ctrl+A / Ctrl+D"), ("Invert selection", "Ctrl+Shift+I"),
                ("Copy / Cut / Paste", "Ctrl+C / X / V"), ("Copy merged", "Ctrl+Shift+C"),
                ("Duplicate selection to layer", "Ctrl+J"), ("Nudge by 1 / 10 pixels", "← / Shift+←")]
        if hasattr(window, "step_frame"):
            keys += [("Play", "Ctrl+Space"), ("Previous frame", "Ctrl+←"), ("Next frame", "Ctrl+→")]
        QMessageBox.information(window, tr("Keyboard shortcuts"),
                                "\n".join(f"{key}    ·    {tr(text)}" for text, key in keys))

    for label, fn in (("Keyboard shortcuts", shortcuts), ("About", lambda: show_about(window)),
                      ("Third-party notices", lambda: show_notices(window))):
        bind(menu.addAction(label, fn), "setText", label)
