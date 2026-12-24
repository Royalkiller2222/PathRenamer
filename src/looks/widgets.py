"""The parts of the window that a style draws: background, panes, header and
the preview's rows. (The Original style uses none of these.)"""
import time

from PyQt6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtWidgets import QFrame, QStyle, QStyledItemDelegate, QWidget

from looks import kit
from looks.base import smooth

KIND, SHORT = Qt.ItemDataRole.UserRole, Qt.ItemDataRole.UserRole + 1      # stored with every preview cell
SOURCE, MATCH, PATH, SUBS, STATUS = range(5)                              # the preview's columns


class Canvas(QWidget):
    """The window's background; drawn once per size."""
    def __init__(self, look, parent=None):
        super().__init__(parent)
        self.look = look
        self._pic = None

    def paintEvent(self, event):
        ratio = self.devicePixelRatioF()
        size = self.size() * ratio
        if self._pic is None or self._pic.size() != size:
            self._pic = QPixmap(size)
            self._pic.setDevicePixelRatio(ratio)
            p = QPainter(self._pic)
            smooth(p)
            self.look.canvas(p, QRectF(self.rect()))
            p.end()
        p = QPainter(self)
        p.drawPixmap(0, 0, self._pic)


class Pane(QFrame):
    """A frame the style can draw on."""
    def __init__(self, look, name, parent=None):
        super().__init__(parent)
        self.look, self.part = look, name
        self.drop_zone = None    # the files pane: filled by the picture of the empty list

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        smooth(p)
        r = QRectF(self.rect())
        if self.drop_zone is not None and self.look.drop_full and self.drop_zone.isVisible():
            edge = self.look.tokens.get("bw", 1)
            self.look.drop(p, r.adjusted(edge, self.drop_zone.mapTo(self, QPoint(0, 0)).y(), -edge, -edge),
                           self.drop_zone.hover)
        self.look.panel(p, r, self.part)


class State:
    """What the header tells: the media type, the counts of the preview and
    what is going on."""
    kind = "TV Shows"
    files = ready = check = conflicts = errors = 0
    done, total = 0, 0           # while looking up names
    scanning = False
    clock = 0.0                  # seconds of movement so far (stands still when nothing happens)
    since = 9.0                  # seconds since the counts changed
    before = (0, 0, 0)           # the counts before that

    @property
    def counts(self):
        return self.ready, self.check, self.conflicts

    @property
    def previewed(self):
        return bool(self.ready or self.check or self.conflicts or self.errors)

    @property
    def parts(self):
        """[(6, "ready"), (1, "to check")]: the counts worth showing."""
        words = ((self.ready, "ready"), (self.check, "to check"),
                 (self.conflicts, "conflict" if self.conflicts == 1 else "conflicts"),
                 (self.errors, "skipped"))
        return [(n, w) for n, w in words if n]

    @property
    def message(self):
        if self.scanning:
            return f"Looking up {self.done} of {self.total}" if self.total else "Looking up names"
        if self.files:
            return f"{self.files} file{'s' if self.files != 1 else ''} waiting"
        return "Drop in your files"


class Banner(QWidget):
    """The header of a style: says what is going on, and moves while names
    are looked up."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.look = None
        self.state = State()
        self.animate = True
        self._changed = 0.0
        self._last = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self.setMinimumWidth(200)

    def set_look(self, look):
        self.look = look
        if look is not None:
            self.setFixedHeight(look.banner_h)
        self.update()

    def tell(self, **values):
        """New facts to show."""
        s = self.state
        old = s.counts
        for k, v in values.items():
            setattr(s, k, v)
        if s.counts != old:
            s.before = old
            self._changed = time.monotonic()
            s.since = 0.0 if self.animate else 9.0
        if self.look is not None and self.animate and (s.scanning or s.since < 1) and not self._timer.isActive():
            self._last = time.monotonic()
            self._timer.start()
        self.update()

    def _tick(self):
        s, now = self.state, time.monotonic()
        if s.scanning:
            s.clock += now - self._last
        self._last = now
        s.since = now - self._changed
        if not self.isVisible() or not (s.scanning or s.since < 1):
            s.since = 9.0
            self._timer.stop()
        self.update()

    def paintEvent(self, event):
        if self.look is not None:
            p = QPainter(self)
            smooth(p)
            self.look.banner(p, QRectF(self.rect()), self.state)


class RowDelegate(QStyledItemDelegate):
    """Draws the preview's rows in the style: the row as one shape, then each
    cell. The new file name stands out from the folder it goes to."""
    def __init__(self, table):
        super().__init__(table)
        self.table = table
        self.look = None

    def _blocks(self, index):
        """[(role, text)] of a cell, from top to bottom."""
        text, column = str(index.data() or ""), index.column()
        if column == SOURCE:
            return [("source", text)]
        if column == MATCH:
            first, _, rest = text.partition("\n")
            if index.data(KIND) == "error":
                first = ""
            return [b for b in (("match", first), ("reason", rest.replace("\n", " "))) if b[1]]
        if column == PATH:
            if index.data(KIND) == "error":
                return [("reason", index.data(SHORT) or "")]
            cut = max(text.rfind("/"), text.rfind("\\")) + 1
            return [b for b in (("folder", text[:cut]), ("name", text[cut:])) if b[1]]
        if column == SUBS:
            return [("subs", text.split()[0])]       # "2 subtitles": just the number
        return []

    def _key(self, role):
        family, px, bold = self.look.type[role]
        return getattr(self.look, family), px, bold

    def sizeHint(self, option, index):
        px, py = self.look.pad
        width = self.table.columnWidth(index.column()) - 2 * px
        height = sum(kit.wrapped(t, self._key(r), width)[1] for r, t in self._blocks(index))
        dense = self.table.density == "compact"
        return QSize(60, int(max(height + 2 * (py // 2 if dense else py), self.look.row_h - (12 if dense else 0))
                             + self.look.gap + .99))

    def paint(self, p, option, index):
        look, table, r = self.look, self.table, QRectF(option.rect)
        kind = index.data(KIND) or "ok"
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        header = table.horizontalHeader()
        whole = QRectF(table.columnViewportPosition(0), r.y(), header.length(), r.height() - look.gap)
        age = table.age(index.row())
        if age < 0:
            return
        p.save()
        p.setClipRect(r)
        smooth(p)
        if age < 1:
            look.arrive(p, whole, age)
        look.row(p, whole, table.columnViewportPosition(STATUS), kind, selected, index.row())
        r.setHeight(whole.height())
        if index.column() == STATUS:
            look.status(p, r.adjusted(4, 0, -4, 0), kind, index.data(SHORT) or "", selected)
        else:
            px = look.pad[0]
            blocks = [(role, *kit.wrapped(look.text_at(role, t, age, index.row()) if age < 1 else t,
                                          self._key(role), int(r.width() - 2 * px)))
                      for role, t in self._blocks(index)]
            y = r.y() + (r.height() - sum(h for _, _, h in blocks)) / 2
            for role, layout, h in blocks:
                p.setPen(kit.col(look.ink(role, kind, selected)))
                layout.draw(p, QPointF(r.x() + px, y))
                y += h
        p.restore()
