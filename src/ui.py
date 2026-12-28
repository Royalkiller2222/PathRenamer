"""Small helpers that several windows use."""
import logging
import os
import re
import threading
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QStyledItemDelegate

log = logging.getLogger("PathRenamer")


class BackgroundJobs(QObject):
    """Runs slow work (network, long calculations) in a background thread and
    hands the result back on the UI thread as on_done(result, error)."""
    _done = pyqtSignal(object, object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.running = 0
        self._done.connect(self._deliver)

    def run(self, work, on_done=None):
        self.running += 1

        def target():
            try:
                result, error = work(), None
            except Exception as e:
                log.warning(f"Background job failed: {e!r}")
                result, error = None, e
            try:
                self._done.emit(on_done, result, error)
            except RuntimeError:              # closed meanwhile
                pass
        threading.Thread(target=target, daemon=True).start()

    def _deliver(self, on_done, result, error):
        self.running -= 1
        if on_done is None:
            return
        try:
            on_done(result, error)
        except RuntimeError as e:             # its window was closed meanwhile
            if "has been deleted" not in str(e):
                raise


def breakable(text):
    """The text with places where a line may end inside long names: after dots,
    dashes and the like ("Show.S01E01.1080p.WEB-GRP.mkv" has no spaces)."""
    return re.sub(r"(?<=\w\w)[._\-/\\](?=\w)|\w{18}(?=\w)", lambda m: m.group() + "\u200b", text)      # (not in "H.264")


class WrapDelegate(QStyledItemDelegate):
    """Long texts are wrapped, also names without spaces, in rows tall enough
    for every line, so nothing is ever cut off."""
    def room(self, index):
        """The width for the text: the column without padding and margins."""
        return self.parent().columnWidth(index.column()) - 34

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.text = breakable(option.text)

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        width = self.room(index)
        text = index.data() or ""
        if width > 20 and text:
            needed = option.fontMetrics.boundingRect(0, 0, width, 100000, int(Qt.TextFlag.TextWordWrap), breakable(text))
            size.setHeight(max(size.height(), needed.height() + 12))
        return size


def show_in_folder(path):
    """The file's folder in Explorer, with the file selected."""
    path = Path(path)
    if os.name == "nt" and path.exists():
        import subprocess
        subprocess.Popen(["explorer", "/select,", str(path)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path if path.is_dir() else path.parent)))
