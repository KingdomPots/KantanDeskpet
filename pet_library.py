"""My Pets launcher for editable, self-contained Deskpet files."""
from pathlib import Path
from shutil import copyfileobj

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QBoxLayout, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget,
                              QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)
from PIL.ImageQt import ImageQt

from deskpet import load_project
from project_storage import library_folder, library_settings, recovery_files
from about import language_combo, show_about
from localization import bind, tr, product_name, on_language_change


class PetLibrary(QDialog):
    def __init__(self, style):
        super().__init__()
        self.selection = None
        self.setWindowTitle(f"{product_name()} — {tr('My Pets')}")
        self.setStyleSheet(style)
        self.resize(680, 465)
        self.setMinimumSize(320, 300)
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        title = bind(QLabel(), "setText", "My Pets")
        title.setObjectName("brand")
        header.addWidget(title)
        header.addStretch()
        self.languages = language_combo(self)
        header.addWidget(self.languages)
        bind(self.button(header, "", lambda: show_about(self)), "setText", "About")
        layout.addLayout(header)
        self.pets = QListWidget()
        self.pets.setViewMode(QListWidget.IconMode)
        self.pets.setResizeMode(QListWidget.Adjust)
        self.pets.setMovement(QListWidget.Static)
        self.pets.setGridSize(QSize(143, 124))
        self.pets.setIconSize(QSize(86, 86))
        self.pets.setWordWrap(True)
        self.pets.setTextElideMode(Qt.ElideRight)
        self.pets.itemDoubleClicked.connect(lambda item: self.choose_item(False))
        layout.addWidget(self.pets)
        self.commands = QBoxLayout(QBoxLayout.LeftToRight)
        layout.addLayout(self.commands)
        create, files = QHBoxLayout(), QHBoxLayout()
        self.commands.addLayout(create)
        self.commands.addLayout(files)
        self.new_buttons = {}
        for mode in ("2D", "Skeletal"):
            self.new_buttons[mode] = self.button(create, tr("New " + mode), lambda checked=False, mode=mode: self.choose(mode, True))
        self.open_button = self.button(files, tr("Open file…"), self.open_file)
        self.add_button = self.button(files, tr("Add a copy…"), self.add_copy)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.run_button = self.button(controls, tr("Run"), lambda: self.choose_item(False))
        self.run_button.setObjectName("primary")
        self.edit_button = self.button(controls, tr("Edit"), lambda: self.choose_item(True))
        controls.addStretch()
        self.folder_button = self.button(controls, tr("Library folder…"), self.choose_folder)
        self.pets.itemSelectionChanged.connect(self.sync_buttons)
        self.refresh()
        on_language_change(self, self.refresh_language)

    def arrange_commands(self):
        buttons = [*self.new_buttons.values(), self.open_button, self.add_button]
        needed = sum(b.sizeHint().width() for b in buttons) + 3 * self.commands.spacing()
        narrow = self.contentsRect().width() - self.layout().contentsMargins().left() * 2 < needed
        self.commands.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange_commands()

    def refresh_language(self):
        self.setWindowTitle(f"{product_name()} — {tr('My Pets')}")
        for mode, widget in self.new_buttons.items():
            widget.setText(tr("New " + mode))
        self.open_button.setText(tr("Open file…"))
        self.add_button.setText(tr("Add a copy…"))
        self.run_button.setText(tr("Run"))
        self.edit_button.setText(tr("Edit"))
        self.folder_button.setText(tr("Library folder…"))
        self.arrange_commands()
        for i in range(self.pets.count()):
            self.localize_item(self.pets.item(i))

    def localize_item(self, item):
        path, recovered = item.data(Qt.UserRole)
        stem = Path(path).stem
        label = stem.rsplit("-", 1)[0] + " (" + tr("Recovered") + ")" if recovered else stem
        item.setText(label)
        item.setToolTip(tr("{name}\n{mode}\n{path}").format(
            name=label, mode=tr(item.data(Qt.UserRole + 1)), path=path))

    def button(self, row, label, action):
        button = QPushButton(label)
        button.clicked.connect(action)
        row.addWidget(button)
        return button

    def sync_buttons(self):
        items = self.pets.selectedItems()
        self.edit_button.setEnabled(bool(items))
        self.run_button.setEnabled(bool(items) and not items[0].data(Qt.UserRole)[1])

    def refresh(self):
        self.pets.clear()
        entries = [(path, True) for path in recovery_files()]
        entries += [(path, False) for path in sorted(library_folder().glob("*.deskpet"))]
        for path, recovered in entries:
            try:
                pet = load_project(None, path)
                art = pet.render("Idle", 0, False).copy()
                art.thumbnail((86, 86))
                thumbnail = QIcon(QPixmap.fromImage(ImageQt(art)))
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                continue
            item = QListWidgetItem(thumbnail, "")
            item.setData(Qt.UserRole, (str(path), recovered))
            item.setData(Qt.UserRole + 1, pet.mode)
            self.localize_item(item)
            self.pets.addItem(item)
        self.sync_buttons()

    def choose(self, target, edit=False, recovered=False):
        self.selection = target, edit, recovered
        self.accept()

    def choose_item(self, edit):
        items = self.pets.selectedItems()
        if items:
            path, recovered = items[0].data(Qt.UserRole)
            self.choose(path, edit or recovered, recovered)

    def pick_file(self):
        name, _ = QFileDialog.getOpenFileName(self, tr("Open pet"), str(library_folder()), tr("Deskpet project (*.deskpet)"))
        return Path(name) if name else None

    def open_file(self):
        path = self.pick_file()
        if path is not None:
            self.choose(str(path))

    def add_copy(self):
        source = self.pick_file()
        if source is None:
            return
        try:
            load_project(None, source)
            folder = library_folder()
            folder.mkdir(parents=True, exist_ok=True)
            number = 1
            with source.open("rb") as contents:
                while True:
                    name = source.name if number == 1 else f"{source.stem} ({number}).deskpet"
                    destination = folder / name
                    try:
                        output = destination.open("xb")
                    except FileExistsError:
                        number += 1
                        continue
                    try:
                        with output:
                            copyfileobj(contents, output)
                    except OSError:
                        destination.unlink(missing_ok=True)
                        raise
                    break
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            QMessageBox.warning(self, tr("Add a copy"), tr(str(exc)))
            return
        self.refresh()

    def choose_folder(self):
        directory = QFileDialog.getExistingDirectory(self, tr("Choose library folder"), str(library_folder()))
        if directory:
            library_settings().setValue("folder", directory)
            self.refresh()
