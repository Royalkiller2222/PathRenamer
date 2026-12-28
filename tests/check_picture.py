"""Does the subtitle really appear in the picture on this computer? Opens a
window on the real screen, so it isn't one of the tests: the release workflow
runs it on Windows for every pull request. Prints what it saw; exits with 1
when the text can't be seen."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PyQt6.QtGui import QColor, QImage
from PyQt6.QtMultimedia import QVideoFrame
from PyQt6.QtWidgets import QApplication

from player import Picture

app = QApplication([])
picture = Picture()
picture.resize(960, 540)
picture.show()
grey = QImage(960, 540, QImage.Format.Format_RGB32)
grey.fill(QColor(90, 90, 90))


def look(seconds=1.5):
    """(how many points of the window's lower half are white, is the picture there)"""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    corner = picture.mapToGlobal(picture.rect().topLeft())         # from the screen: Windows can't copy the window itself
    seen = picture.screen().grabWindow(0, corner.x(), corner.y(), picture.width(), picture.height()).toImage()
    w, h = seen.width(), seen.height()
    points = [seen.pixelColor(x, y).lightness() for y in range(h // 2, h, 2) for x in range(0, w, 2)]
    return sum(p > 220 for p in points), sum(60 < p < 120 for p in points) > len(points) / 3


look(1.0)
picture.videoSink().setVideoFrame(QVideoFrame(grey))
without, shown = look()
picture.say("You can read this", still=True)
with_text, _ = look()
picture.say("", still=True)
gone, _ = look()
print(f"platform {app.platformName()}, picture shown: {shown}, white points: {without} without text, "
      f"{with_text} with it, {gone} after it was taken away")
sys.exit(0 if shown and with_text > without + 100 and gone <= without + 20 else 1)
