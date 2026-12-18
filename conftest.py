"""Shared pytest setup. Run the whole suite from the repository root with `python -m pytest`."""
import os
import sys

# Qt reads these when the first QApplication starts, so set them before any test imports Qt.
# Set QT_QPA_PLATFORM=windows (or xcb) yourself to watch the windows on screen.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform.startswith("linux") and os.geteuid() == 0:
    # Chromium, inside Qt WebEngine, refuses to start its sandbox as root (CI containers).
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

import pytest


@pytest.fixture(scope="session")
def qapp():
    """The one QApplication every Qt test shares."""
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication(["Kantan Deskpet tests"])


@pytest.fixture
def folder(tmp_path):
    return tmp_path


@pytest.fixture(autouse=True)
def english_interface():
    """Start each test in English, whatever language the developer's own settings choose."""
    from localization import initialize
    initialize("en")
    yield
    initialize("en")
