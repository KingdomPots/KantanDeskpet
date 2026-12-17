"""Deskpet presentation strings. IDs, shortcuts and user content stay unchanged."""
import json
from pathlib import Path
import sys

from PySide6.QtCore import (QCoreApplication, QLibraryInfo, QLocale, QObject,
                            QSettings, QTranslator, Signal, Slot)
from app_metadata import PRODUCER, PRODUCT

ROOT = Path(__file__).parent / "translations"
LANGUAGES = json.loads((ROOT / "languages.json").read_text("utf-8"))
_preference = "system"
_locale = "en"
_messages = {}
_qt = None
_catalog = None


def preference():
    return _preference


def product_name():
    return LANGUAGES[_locale][1]


def locale_code():
    return _locale


def resolve(value):
    code = value.replace("-", "_")
    if code == "system":
        code = QLocale.system().name()
        if code.split("_")[0] not in ("ru", "ja", "zh", "en") and code not in LANGUAGES:
            return "en"
    if code in LANGUAGES:
        return code
    if code.lower().startswith("zh"):
        if code.lower() in ("zh", "zh_cn", "zh_hans", "zh_sg", "zh_hans_cn"):
            return "zh_CN"
        if code.lower() in ("zh_tw", "zh_hk", "zh_hant", "zh_mo", "zh_hant_tw"):
            return "zh_TW"
    key = code.split("_")[0].lower()
    if key in LANGUAGES:
        return key
    raise ValueError(value)


def read_sources(root=ROOT):
    """Read the editable catalogues in development and for build validation."""
    rows = {}
    for path in sorted(root.glob("*.tsv")):
        for n, line in enumerate(path.read_text("utf-8-sig").splitlines(), 1):
            if not line.strip():
                continue
            fields = [v.replace("\\n", "\n") for v in line.split("\t")]
            if len(fields) != len(LANGUAGES) or not all(fields):
                raise ValueError(f"{path}:{n} expected {len(LANGUAGES)} fields")
            rows.setdefault(fields[0], dict(zip(LANGUAGES, fields)))
    return rows


def tr(source):
    if source.startswith("Choose a project for Kantan Deskpet ") and source.endswith(("Skeletal", "2D")):
        return tr("Choose a project for Kantan Deskpet ") + tr(source.split()[-1])
    if _catalog is not None:
        return _catalog.translate("Deskpet", source) or source
    return _messages.get(source, source)


def action_name(name):
    return tr(name) if name in ("Idle", "Sleep", "Wake up", "Active", "Wave") else name


class _Changes(QObject):
    changed = Signal()


_changes = _Changes()


class _Binding(QObject):
    def __init__(self, widget, callback):
        super().__init__(widget)
        self.callback = callback
        _changes.changed.connect(self.apply)

    @Slot()
    def apply(self):
        self.callback()


def on_language_change(widget, callback):
    _Binding(widget, callback)


def bind(widget, method, source):
    """Attach static text to a widget. Rebinding replaces e.g. Play with Stop."""
    if not hasattr(widget, "_deskpet_strings"):
        widget._deskpet_strings = {}
        def update():
            for setter, key in widget._deskpet_strings.items():
                getattr(widget, setter)(tr(key))
        on_language_change(widget, update)
    widget._deskpet_strings[method] = source
    getattr(widget, method)(tr(source))
    return widget


def initialize(language=None):
    global _preference, _locale, _messages, _qt, _catalog
    if language is None:
        language = QSettings(PRODUCER, PRODUCT).value("language", "system", type=str)
        if language not in ("system", *LANGUAGES):
            language = "system"
    code = resolve(language)
    _preference = language if language == "system" else code
    _locale = code
    _messages = {}
    _catalog = None
    if code != "en":
        if getattr(sys, "frozen", False):
            _catalog = QTranslator()
            if not _catalog.load(str(ROOT / f"deskpet_{code}.qm")):
                raise RuntimeError(f"Missing Deskpet catalogue: {code}")
        else:
            _messages = {src: row[code] for src, row in read_sources().items()}
    app = QCoreApplication.instance()
    if app is not None:
        if _qt:
            app.removeTranslator(_qt)
        _qt = QTranslator()
        if _qt.load("qtbase_" + code, QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
            app.installTranslator(_qt)
        app.setApplicationDisplayName(product_name())
    _changes.changed.emit()
    return code


def set_language(value):
    initialize(value)
    QSettings(PRODUCER, PRODUCT).setValue("language", _preference)
