"""PNG output is independent of project storage and history."""

from pathlib import Path
from PIL import Image
from PySide6.QtCore import Qt, QSaveFile, QIODevice
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QComboBox,
    QCheckBox,
    QDialogButtonBox,
    QLabel,
    QFormLayout,
    QPushButton,
    QColorDialog,
    QFileDialog,
    QDoubleSpinBox,
    QMessageBox,
)
from io import BytesIO
from localization import tr


def export_pixels(source, scale, trim, background):
    if trim and (box := source.getbbox()):
        source = source.crop(box)
    size = tuple(max(1, round(n * scale)) for n in source.size)
    if max(size) > 8192 or size[0] * size[1] > 16777216:
        raise ValueError(tr("Canvas is too large."))
    if size != source.size:
        source = source.resize(size, Image.Resampling.NEAREST)
    if background:
        source = Image.alpha_composite(Image.new("RGBA", size, background), source)
    return source


def save_png(path, image):
    buffer = BytesIO()
    image.save(buffer, "PNG")
    file = QSaveFile(str(path))
    if (
        not file.open(QIODevice.WriteOnly)
        or file.write(buffer.getvalue()) != buffer.tell()
        or not file.commit()
    ):
        raise OSError(file.errorString())


class ExportDialog(QDialog):
    def __init__(self, owner, sources, settings):
        super().__init__(owner)
        self.setWindowTitle(tr("Export art"))
        self.setWindowModality(Qt.ApplicationModal)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.settings = settings
        self.sources = sources
        form = QFormLayout(self)
        self.target = QComboBox()
        self.target.addItems([tr(name) for name in sources])
        form.addRow(tr("Export"), self.target)
        self.scale = QComboBox()
        self.scale.addItems(["1×", "2×", "4×", tr("Custom")])
        self.custom = QDoubleSpinBox()
        self.custom.setRange(0.01, 16)
        self.custom.setSuffix("×")
        factor = settings.value("png/scale", 1.0, float)
        self.custom.setValue(factor)
        self.scale.setCurrentIndex({1: 0, 2: 1, 4: 2}.get(factor, 3))
        form.addRow(tr("Scale"), self.scale)
        form.addRow(self.custom)
        self.trim = QCheckBox(tr("Trim transparent edges"))
        self.trim.setChecked(settings.value("png/trim", False, bool))
        form.addRow(self.trim)
        self.background = QComboBox()
        self.background.addItems([tr("Transparent"), tr("Solid colour")])
        self.background.setCurrentIndex(settings.value("png/solid", 0, int))
        form.addRow(tr("Background"), self.background)
        self.colour = QPushButton(settings.value("png/colour", "#ffffff"))
        self.colour.clicked.connect(self.pick)
        form.addRow(self.colour)
        self.dimensions = QLabel()
        form.addRow(self.dimensions)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.save_button = buttons.button(QDialogButtonBox.Save)
        self.save_button.setText(tr("Export"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("Cancel"))
        buttons.accepted.connect(self.export)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        for signal in (
            self.target.currentIndexChanged,
            self.scale.currentIndexChanged,
            self.trim.toggled,
            self.custom.valueChanged,
            self.background.currentIndexChanged,
        ):
            signal.connect(self.preview)
        self.preview()

    def pick(self):
        colour = QColorDialog.getColor(QColor(self.colour.text()), self)
        if colour.isValid():
            self.colour.setText(colour.name())

    def preview(self):
        self.custom.setVisible(self.scale.currentIndex() == 3)
        self.colour.setVisible(bool(self.background.currentIndex()))
        self.factor = [1, 2, 4, self.custom.value()][self.scale.currentIndex()]
        self.image = list(self.sources.values())[self.target.currentIndex()]
        box = self.image.getbbox() if self.trim.isChecked() else None
        w, h = self.image.size if not box else (box[2] - box[0], box[3] - box[1])
        w, h = max(1, round(w * self.factor)), max(1, round(h * self.factor))
        valid = max(w, h) <= 8192 and w * h <= 16777216
        self.dimensions.setText(
            f"{w} × {h} px" if valid else tr("Canvas is too large.")
        )
        self.save_button.setEnabled(valid)

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export PNG"),
            str(Path(self.settings.value("png/directory", "")) / "art.png"),
            "PNG (*.png)",
        )
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
            if Path(path).exists():
                QMessageBox.warning(self, tr("Export"), path)
                return
        solid = self.background.currentIndex()
        try:
            save_png(
                path,
                export_pixels(
                    self.image,
                    self.factor,
                    self.trim.isChecked(),
                    self.colour.text() if solid else None,
                ),
            )
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, tr("Export"), str(exc))
            return
        for key, value in dict(
            directory=str(Path(path).parent),
            scale=self.factor,
            trim=self.trim.isChecked(),
            colour=self.colour.text(),
            solid=solid,
        ).items():
            self.settings.setValue("png/" + key, value)
        self.accept()
