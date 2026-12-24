"""Drawing helpers shared by the styles: colours, fonts, wrapped text, icons."""
import re
from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QIcon, QPainter, QPainterPath, QPen, QPixmap,
                         QTextLayout, QTextOption)

HERE = Path(__file__).parent
A = Qt.AlignmentFlag
LEFT, CENTER, RIGHT = A.AlignLeft | A.AlignVCenter, A.AlignCenter, A.AlignRight | A.AlignVCenter


def col(value, alpha=1.0):
    c = QColor(value)
    if alpha < 1:
        c.setAlphaF(alpha)
    return c


@lru_cache(maxsize=None)
def add_font(name):
    """Make a bundled font file usable (once)."""
    return QFontDatabase.addApplicationFont(str(HERE / "fonts" / name)) >= 0


@lru_cache(maxsize=None)
def font(family, px, bold=False, spacing=0.0):
    f = QFont([family, "Segoe UI", "Arial"])
    f.setPixelSize(int(px))
    f.setBold(bold)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def width_of(text, f):
    return QFontMetricsF(f).horizontalAdvance(text)


def fitted(text, family, px, width, bold=False, smallest=12):
    """The font at px, or smaller when the text would not fit in width."""
    while px > smallest and width_of(text, font(family, px, bold)) > width:
        px -= 1
    return font(family, px, bold)


def write(p, rect, text, f, color, align=LEFT):
    """One line of text, shortened with "…" when it doesn't fit."""
    p.setFont(f)
    p.setPen(QColor(color))
    text = QFontMetricsF(f).elidedText(text, Qt.TextElideMode.ElideRight, rect.width() + 1)
    p.drawText(rect, int(align | Qt.TextFlag.TextSingleLine), text)


# ── Wrapped text ─────────────────────────────────────────────────────
_SOFT = re.compile(r"(?<=[\\/._\-])(?=\w)(?!\w{1,4}$)")


def _broken(text, f, width):
    """Line breaks for a text: between words; a folder after its slashes; and
    a file name without spaces after a dot or dash (not before ".mkv")."""
    advance = QFontMetricsF(f).horizontalAdvance
    words = re.findall(r"[^\\/]*[\\/]+|[^\\/]+" if text[-1:] in ("/", "\\") else r"\S+\s*", text)
    lines, line = [], ""
    for word in words:
        for part in _SOFT.split(word) if advance(word.rstrip()) > width else [word]:
            if line and advance((line + part).rstrip()) > width:
                lines.append(line.rstrip())
                line = part
            else:
                line += part
    return "\u2028".join(lines + [line])


@lru_cache(maxsize=4000)
def wrapped(text, f_key, width):
    """(layout, height) of a text wrapped to width."""
    f = font(*f_key)
    layout = QTextLayout(_broken(text, f, width), f)
    option = QTextOption(A.AlignLeft)
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    layout.setCacheEnabled(True)
    layout.beginLayout()
    y = 0.0
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(max(20, width))
        line.setPosition(QPointF(0, y))
        y += line.height()
    layout.endLayout()
    return layout, y


# ── Shapes ───────────────────────────────────────────────────────────
def rounded(rect, r):
    path = QPainterPath()
    path.addRoundedRect(QRectF(rect), r, r)
    return path


def polygon(*points):
    path = QPainterPath(QPointF(*points[0]))
    for pt in points[1:]:
        path.lineTo(QPointF(*pt))
    path.closeSubpath()
    return path


# ── Icons (drawn, so they take any colour and stay sharp) ────────────
def draw_icon(p, name, r, color, weight=1.9):
    """Draw an icon of the 16 × 16 grid into rect r."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(r.x(), r.y())
    p.scale(r.width() / 16, r.height() / 16)
    pen = QPen(QColor(color), weight, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    def lines(*pts):
        path = QPainterPath(QPointF(*pts[0]))
        for pt in pts[1:]:
            path.lineTo(QPointF(*pt))
        p.drawPath(path)

    def solid(*shapes):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        for s in shapes:
            p.drawPath(polygon(*s))
    if name == "check":
        lines((2.8, 8.6), (6.4, 12.2), (13.2, 4.2))
    elif name == "cross":
        lines((3.8, 3.8), (12.2, 12.2))
        lines((12.2, 3.8), (3.8, 12.2))
    elif name == "undo":
        path = QPainterPath(QPointF(3, 6))
        path.lineTo(9.6, 6)
        path.arcTo(QRectF(6.1, 6, 7, 7), 90, -180)
        path.lineTo(5.4, 13)
        p.drawPath(path)
        lines((5.8, 3), (2.8, 6), (5.8, 9))
    elif name == "search":
        p.drawEllipse(QRectF(2.4, 2.4, 8.4, 8.4))
        lines((10, 10), (13.8, 13.8))
    elif name == "refresh":
        path = QPainterPath()
        path.arcMoveTo(QRectF(2.6, 2.6, 10.8, 10.8), 40)
        path.arcTo(QRectF(2.6, 2.6, 10.8, 10.8), 40, 285)
        p.drawPath(path)
        lines((13.4, 1.8), (13, 5.4), (9.6, 4.8))
    elif name == "folder":
        lines((1.8, 12.8), (1.8, 3.6), (6, 3.6), (7.6, 5.4), (14.2, 5.4), (14.2, 12.8), (1.8, 12.8))
    elif name == "arrow":
        lines((2, 8), (13.6, 8))
        lines((8.6, 3), (13.8, 8), (8.6, 13))
    elif name == "down":
        lines((8, 2), (8, 13.4))
        lines((3, 8.6), (8, 13.8), (13, 8.6))
    elif name == "warn":
        lines((8, 3), (8, 8.8))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(8, 12.4), weight * .72, weight * .72)
    elif name == "play":
        solid(((4, 2.4), (13.4, 8), (4, 13.6)))
    elif name == "rewind":
        solid(((8, 2.8), (8, 13.2), (1, 8)), ((15, 2.8), (15, 13.2), (8, 8)))
    elif name == "eject":
        solid(((8, 2.4), (14, 9), (2, 9)), ((2, 11), (14, 11), (14, 13.4), (2, 13.4)))
    elif name == "record":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(8, 8), 5.2, 5.2)
    p.restore()


def icon(name, color, disabled):
    out = QIcon()
    for mode, c in ((QIcon.Mode.Normal, color), (QIcon.Mode.Disabled, disabled)):
        pm = QPixmap(QSize(64, 64))
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        draw_icon(p, name, QRectF(0, 0, 64, 64), c)
        p.end()
        out.addPixmap(pm, mode)
    return out
