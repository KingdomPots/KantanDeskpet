"""Shared dark theme for the editor, painting window and launcher."""
from pathlib import Path

STYLE = """
QMainWindow, QWidget { background:#23272c; color:#e4e8e8; font:9pt "Segoe UI"; }
QWidget#panel { background:#292e33; }
QToolBar, QMenuBar, QStatusBar { background:#202429; border:0; spacing:3px; }
QMenuBar::item:selected, QMenu::item:selected { background:#405954; }
QLabel#brand { font-size:10pt; font-weight:600; padding:0 6px; background:transparent; }
QLabel#dockName { font-weight:600; color:#ecf1ef; }
QWidget#timelineActions { border-right:1px solid #464e53; background:transparent; }
QWidget#timelineActions QCheckBox, QWidget#inspector, QWidget#inspector QWidget { background:#292e33; }

QWidget#inspector QLabel#componentName { font-size:11pt; font-weight:600; }
QWidget#inspector QLabel#componentPreview { border:1px solid #464e53; border-radius:4px; background:#202529; }
QWidget#inspector QPushButton { background:#343b40; }
QWidget#inspector QPushButton#primary { background:#9cdac5; }
QWidget#inspector QPushButton:hover { border-color:#8ccbb8; }
QPushButton#statePicker { text-align:left; padding:4px 18px 4px 7px; }
QMenu { padding:4px; border:1px solid #464e53; }
QMenu::item { padding:5px 18px 5px 26px; }
QMenu::separator { height:1px; background:#464e53; margin:4px; }
QWidget#dockHeader { background:#242a30; border-bottom:1px solid #394149; }
QWidget#dockHeader QLabel, QWidget#panel QLabel { background:transparent; }
QLabel#value { color:#9dd9c7; }
QPushButton, QComboBox, QToolButton { background:#343b40; border:1px solid #464e52;
 border-radius:4px; padding:4px 8px; }
QPushButton:hover, QToolButton:hover { background:#424c51; }
QPushButton:checked, QToolButton:checked { background:#355c54; color:#c0f7e4; border-color:#599181; }
QPushButton#primary { background:#9cdac5; color:#182d27; font-weight:600; }
QToolButton#small { background:transparent; border:0; padding:2px; color:#b7c4cb; font-size:11pt; }
QToolButton#small:hover { background:#424c51; color:white; }
QToolButton#small:checked { background:#34554f; }
QToolButton#small:disabled { background:transparent; }
QMenuBar::item { padding:4px 9px; background:transparent; }
QToolBar#Project::separator { width:1px; background:#40484f; margin:5px 4px; }
QToolBar#Project QWidget { background:transparent; }
QToolBar#Project QPushButton { padding:4px 10px; }
QToolBar#Project QPushButton#primary { background:#9cdac5; }
QToolBar#Project QPushButton#primary:hover { background:#b8eada; }
QToolBar#Project QToolButton { border-color:transparent; }
QToolBar#Project QToolButton:hover, QToolBar#Project QPushButton:hover { background:#354049; }
QWidget#panel QCheckBox, QWidget#panel QSlider, QStatusBar QLabel { background:transparent; }
QStatusBar { color:#b6c1cb; padding-left:5px; }
QListWidget#components::item { padding:3px 5px; border-radius:3px; }
QListWidget#components::item:hover:!selected { background:#303a40; }
QAbstractSpinBox, QWidget#inspector QSpinBox { padding:3px 5px; min-height:18px; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { width:18px; border:0; background:#343d45; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background:#47655e; }
QAbstractSpinBox::up-arrow { image:url("@assets/up.svg"); width:10px; height:7px; }
QAbstractSpinBox::down-arrow, QComboBox::down-arrow, QPushButton::menu-indicator {
 image:url("@assets/down.svg"); width:10px; height:7px; }
QPushButton::menu-indicator { subcontrol-origin:padding; subcontrol-position:center right; right:6px; }
QComboBox { padding-right:20px; background:#20262b; }
QComboBox::drop-down { width:19px; border:0; }
QComboBox QAbstractItemView { padding:3px; selection-background-color:#35584f; }
QWidget#panel QToolButton#iconCommand { padding:3px; }
QWidget#panel QToolButton#iconCommand:checked { background:#365b52; border-color:#82bfae; }
QWidget#panel QToolButton#iconCommand:disabled { border-color:transparent; }
QWidget#panel QToolButton#iconCommand:focus { border-color:#9cdac5; }
QToolButton#iconCommand { padding:3px; min-width:16px; min-height:16px; }
QToolButton:disabled { background:#292e33; border-color:#393f43; }
QToolTip { background:#202529; color:#edf2f1; border:1px solid #596764; padding:5px; }
QToolBar#Project { padding:2px 6px; }
QToolBar#Project QToolButton { padding:3px; }
QToolBar#Project QToolButton:hover, QToolButton#iconCommand:hover { border-color:#6b8983; }
QListWidget { border:1px solid #3e454a; border-radius:4px; background:#202529; outline:0; }
QListWidget::item { padding:3px; } QListWidget::item:selected { background:#35584f; color:#edfff9; }
QSlider::groove:horizontal { height:5px; border-radius:1px; background:#414d51; }
QSlider::sub-page:horizontal { border-radius:1px; background:#76b7a5; }
QSlider::handle:horizontal { width:14px; margin:-4px 0; border:1px solid #8cb6ad;
 border-radius:2px; background:#c6e5dd; }
QSlider::handle:horizontal:hover { background:#e4fbf3; border-color:#b3e4d5; }
QSlider::handle:horizontal:focus { border-color:#f0fff9; }
QSlider::handle:horizontal:pressed { background:#a0d5c4; border-color:#e4fbf3; }
QSlider::sub-page:horizontal:disabled { background:#505c5d; }
QSlider::handle:horizontal:disabled { background:#697578; border-color:#7a8789; }
QMainWindow::separator { background:#171c20; width:4px; height:4px; }
QMainWindow::separator:hover { background:#689c8b; }
QScrollBar:vertical { background:#202529; width:9px; margin:2px; }
QScrollBar:horizontal { background:#202529; height:9px; margin:2px; }
QScrollBar::handle { background:#505d61; border-radius:2px; min-height:18px; min-width:18px; }
QScrollBar::handle:hover { background:#758885; }
QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; }
QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
QTabWidget::pane { border:1px solid #464e53; border-radius:5px; background:#292e33; }
QTabBar::tab { color:#d0dadb; background:#292e33; border:1px solid #464e53;
 border-top-left-radius:5px; border-top-right-radius:5px; padding:8px 18px; margin-right:4px; }
QTabBar::tab:hover { color:#ffffff; background:#424c51; }
QTabBar::tab:selected { color:#182d27; background:#9cdac5; border-color:#9cdac5; font-weight:600; }
QTabBar::tab:focus, QPushButton:focus, QComboBox:focus { border:1px solid #aecfca; }
QLineEdit, QPlainTextEdit, QAbstractSpinBox { background:#1e2327; color:#edf2f1; border:1px solid #505b60;
 border-radius:4px; padding:5px 7px; selection-background-color:#355c54; selection-color:#edfff9;
 placeholder-text-color:#acb9bc; }
QLineEdit:focus, QPlainTextEdit:focus, QAbstractSpinBox:focus { border:1px solid #8ccbb8; }
QPushButton:disabled, QPushButton#primary:disabled { color:#a3aeb0; background:#2c3236; border-color:#424a4e; }
QLabel#sectionTitle { color:#d3ede3; font-weight:600; }
QLabel#viewStatus { color:#c1cece; }
QWidget#companionPage, QWidget#companionPage QLabel, QWidget#companionPage QCheckBox {
 background:#292e33; }

""".replace("@assets", (Path(__file__).parent / "icons/controls").as_posix())
