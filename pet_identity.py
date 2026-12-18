"""Private profile aliases for saved pets, independent of the shared project data."""
from hashlib import sha256
from pathlib import Path
from uuid import uuid4


def profile_for(settings, path, current=None):
    if path is None:
        return current or uuid4().hex
    path = Path(path).resolve()
    digest = sha256(str(path).casefold().encode()).hexdigest()
    location = f"petPaths/{digest}"
    try:
        info = path.stat()
    except OSError:
        info = None
    file_key = (f"petFiles/{info.st_dev}-{info.st_ino}" if info and info.st_ino else None)
    # File IDs survive moves on the same volume. A path survives atomic saves.
    profile = current or (settings.value(file_key) if file_key else None)
    profile = profile or settings.value(location) or uuid4().hex
    old_key = settings.value(f"profiles/{profile}/file")
    if old_key and old_key != file_key and settings.value(old_key) == profile:
        settings.remove(old_key)
    previous = settings.value(f"profiles/{profile}/location")
    if previous and previous != location and settings.value(previous) == profile:
        settings.remove(previous)
    settings.setValue(location, profile)
    settings.setValue(f"profiles/{profile}/location", location)
    if file_key:
        settings.setValue(file_key, profile)
        settings.setValue(f"profiles/{profile}/file", file_key)
    return profile
