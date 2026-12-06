import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# keep the app's saved settings (last file, export folder) out of the person's own
import tempfile  # noqa: E402
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="packit-test-")
# and the saved tool library out of theirs too
os.environ["PACKIT_TOOLS"] = tempfile.mkdtemp(prefix="packit-tools-")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest


@pytest.fixture(scope="session", autouse=True)
def qapp():
    # engraved label text uses Qt's font engine
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app
