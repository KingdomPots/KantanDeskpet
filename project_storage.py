"""Local library, conflict checks, and crash snapshots."""
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QLockFile, QSettings, QStandardPaths


class ProjectChanged(OSError):
    pass


def revision(path):
    try:
        return sha256(path.read_bytes()).digest()
    except FileNotFoundError:
        return None


def library_settings():
    return QSettings("Kantan", "Deskpet Library")


def library_folder():
    documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
    default = Path(documents) / "Kantan Deskpet" / "Pets"
    return Path(library_settings().value("folder", str(default), type=str))


def recovery_folder():
    local = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
    return Path(local) / "Kantan" / "Deskpet" / "Recovery"


def recovery_files():
    for path in recovery_folder().glob("*.deskpet"):
        lock = QLockFile(str(path.with_suffix(".lock")))
        if lock.tryLock(0):
            lock.unlock()
            yield path


class Recovery:
    def __init__(self):
        self.path = None
        self.lock = None
        self.source = None

    def write(self, project, original):
        from deskpet import save_project
        if self.path is None:
            folder = recovery_folder()
            folder.mkdir(parents=True, exist_ok=True)
            name = original.stem if original else "Untitled " + project.mode
            path = folder / f"{name[:60]}-{uuid4().hex}.deskpet"
            lock = QLockFile(str(path.with_suffix(".lock")))
            if not lock.tryLock(0):
                return
            self.path, self.lock = path, lock
        save_project(project, self.path)

    def clear(self):
        for path in (self.path, self.source):
            if path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
        if self.lock is not None:
            self.lock.unlock()
        self.path = self.lock = self.source = None
