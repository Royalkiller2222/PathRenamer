"""Ink: a manga page. Black panels with white gutters, screentone dots, speed
lines and Japanese sound effects; red only where something is wrong."""
import math
from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QImage, QPainter, QPainterPath, QPen

from looks import kit
from looks.base import Look, smooth

INK, PAPER, RED = "#111111", "#ffffff", "#e3122d"


def tone(p, r, step=7, low=0.6, high=2.6, color=INK, across=False):
    """Screentone: dots that grow towards the bottom (or the right)."""
    ratio = p.device().devicePixelRatioF()
    x, y = (math.floor(v * ratio) / ratio for v in (r.left(), r.top()))       # on a whole pixel, to stay sharp
    dots = _dots(r.width(), r.height(), r.left() - x, r.top() - y, step, low, high, color, across, ratio)
    p.drawImage(QPointF(x - step, y - step), dots)


@lru_cache(maxsize=24)
def _dots(width, height, dx, dy, step, low, high, color, across, ratio):
    """The dots as a picture with a border of one step: the header draws them
    again and again while it moves."""
    image = QImage(math.ceil((width + 4 * step) * ratio), math.ceil((height + 4 * step) * ratio),
                   QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(0)
    p = QPainter(image)
    smooth(p)
    p.translate(step + dx, step + dy)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(kit.col(color))
    y, odd = 0, False
    while y < height + step:
        x = step / 2 if odd else 0
        while x < width + step:
            size = low + (high - low) * min(1, x / width if across else y / height)
            if size > .25:
                p.drawEllipse(QPointF(x, y), size, size)
            x += step
        y, odd = y + step / 2, not odd
    p.end()
    return image


def speed_lines(p, r, mid, inner, color, count=70, turn=0.0):
    """Wedges that point at mid from all around, leaving an oval free."""
    far = r.width() + r.height()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(kit.col(color))
    for i in range(count):
        a = math.tau * (i + .35 * math.sin(i * 12.9898)) / count + turn
        wide = .008 + .016 * abs(math.sin(i * 78.233))
        reach = 1 + .5 * abs(math.sin(i * 37.7 + turn * 40))
        tip = (mid.x() + math.cos(a) * inner[0] * reach, mid.y() + math.sin(a) * inner[1] * reach)
        p.drawPath(kit.polygon(tip, (mid.x() + math.cos(a - wide) * far, mid.y() + math.sin(a - wide) * far),
                               (mid.x() + math.cos(a + wide) * far, mid.y() + math.sin(a + wide) * far)))


def burst(c, w, h, points=13):
    """A spiky shout balloon."""
    path = QPainterPath()
    for i in range(points * 2):
        a = math.tau * i / (points * 2) - .2
        k = (1.0 if i % 2 == 0 else .74) * (1 + .09 * math.sin(i * 5.3))
        pt = QPointF(c.x() + math.cos(a) * w * k, c.y() + math.sin(a) * h * k)
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    return path


def lettering(p, at, text, f, fill, edge, width):
    """Big letters with an outline, starting at the baseline point at."""
    path = QPainterPath()
    path.addText(at, f, text)
    p.setPen(QPen(kit.col(edge), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(kit.col(edge))
    p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(kit.col(fill))
    p.drawPath(path)


class Ink(Look):
    key, name = "ink", "Ink"
    note = "A manga page: thick black panels, screentone and sound effects."
    body, display, mono = "Zen Maru Gothic", "Dela Gothic One", "Zen Maru Gothic"
    files = ("DelaGothicOne-Regular.ttf", "ZenMaruGothic-Regular.ttf", "ZenMaruGothic-Bold.ttf")
    size, light = 13, True
    banner_h = 112
    margins = (14, 8, 14, 8)
    pad, gap, row_h, arrive_s, drop_h = (12, 9), 0, 48, 0.3, 0
    drop_full = True
    icons = dict(Look.icons, preview="search")
    type = {"source": ("body", 13, False), "match": ("body", 13, False), "reason": ("body", 12, False),
            "folder": ("body", 12, False), "name": ("body", 14, True), "subs": ("body", 12, False)}
    colors = dict(
        bg=PAPER, text=INK, muted="#5c5c5c", accent=INK, border=INK,
        bar=PAPER, bar_border=INK, surface=PAPER, list_bg=PAPER,
        label_bg="#f1f1f1", tab="#e9e9e9", grid="#c9c9c9",
        button=PAPER, button_border=INK, hover="#e4e4e4", pressed="#c9c9c9",
        selected=INK, soft="#ececec", disabled_bg="#f4f4f4", disabled_text="#9b9b9b",
        preview_bg=PAPER, preview_hover="#e4e4e4", preview_fg=INK,
        rename_bg=INK, rename_hover="#3a3a3a", rename_fg=PAPER, rename_border=INK,
        rename_dis_bg="#dcdcdc", rename_dis_fg="#8b8b8b", rename_dis_border="#bcbcbc",
        remove_bg=PAPER, remove_hover="#ffe5e8", remove_fg=RED,
        remove_dis_bg="#f4f4f4", remove_dis_fg="#9b9b9b", remove_dis_border="#bcbcbc",
        undo_bg=PAPER, undo_hover="#e4e4e4", undo_fg=INK,
        undo_dis_bg="#f4f4f4", undo_dis_fg="#9b9b9b", undo_dis_border="#bcbcbc",
        row_ok_bg=PAPER, row_ok_fg=INK, row_low_bg="#e4e4e4", row_low_fg=INK,
        row_conflict_bg="#ffd9de", row_conflict_fg="#b00a20", row_error_bg="#d5d5d5", row_error_fg="#4a4a4a")
    tokens = dict(r=0, rc=0, bw=3, title_px=17, drop_px=20, on_accent="#ffffff", preview_border=INK, undo_border=INK,
                  over_canvas=INK, seg_bg=PAPER, seg_border=INK, link=INK, selected_text="#ffffff", head=INK,
                  scroll=INK, nav_hover="#ececec", input_pad="6px 10px", btn_pad="6px 15px")
    qss = """
QMenuBar{border-bottom:3px solid #111}
QLineEdit,QComboBox,QAbstractSpinBox{border-width:2px}
QDialog QPushButton:default{background:#111;color:#fff}
QDialog QPushButton:default:hover{background:#444}
QCheckBox::indicator,QRadioButton::indicator{border-width:2px}
#modernRoot QPushButton#flat{border:none}
QHeaderView::section{padding:5px 12px}
#modernRoot QListWidget::item{border-bottom:1px solid #c9c9c9;margin:0}
"""

    def canvas(self, p, r):
        p.fillRect(r, kit.col(PAPER))
        tone(p, QRectF(r.left(), r.top() + r.height() * .4, r.width(), r.height() * .6), 8, 0, 2.8, "#8f8f8f")

    def panel(self, p, r, name):
        if name == "actionBar":                      # a white strip, so its text stays readable
            p.fillRect(r, kit.col(PAPER))
            p.fillRect(QRectF(r.left(), r.top(), r.width(), 3), kit.col(INK))
        elif name == "topBar":
            p.fillRect(r, kit.col(PAPER))

    def banner(self, p, r, s):
        box = r.adjusted(15.5, 12, -15.5, -4)
        slant, gutter = 30, 12
        w = box.width()
        a, b = box.left() + w * .37, box.left() + w * .74

        def frame(x1, x2, s1=slant, s2=slant):
            return kit.polygon((x1 + s1 / 2, box.top()), (x2 + s2 / 2, box.top()),
                               (x2 - s2 / 2, box.bottom()), (x1 - s1 / 2, box.bottom()))
        # 1: what is being renamed, with speed lines
        shape = frame(box.left(), a - gutter, 0)
        p.save()
        p.setClipPath(shape)
        p.fillPath(shape, kit.col(INK))
        speed_lines(p, box, QPointF(box.left() + w * .17, box.center().y()), (w * .15, 34), PAPER, 64,
                    s.clock * .9 if s.scanning else 0)
        f = kit.fitted(s.kind, self.display, 38, w * .31)
        lettering(p, QPointF(box.left() + w * .17 - kit.width_of(s.kind, f) / 2, box.center().y() + f.pixelSize() * .36),
                  s.kind, f, PAPER, INK, 12)
        p.restore()
        # 2: a speech balloon with the counts
        shape2 = frame(a, b)
        p.save()
        p.setClipPath(shape2)
        p.fillPath(shape2, kit.col(PAPER))
        tone(p, QRectF(a - slant, box.top(), b - a + 2 * slant, box.height()), 7, .5, 2.2)
        c = QPointF((a + b) / 2, box.center().y() - 3)
        rx, ry = (b - a) * .41, box.height() * .38
        balloon = QPainterPath()
        balloon.addEllipse(c, rx, ry)
        tail = kit.polygon((c.x() - rx * .8, c.y() + ry * .3), (c.x() - rx * .6, c.y() + ry * .6),
                           (c.x() - rx * 1.02, box.bottom() - 8))
        balloon = balloon.united(tail)
        p.setPen(QPen(kit.col(INK), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(kit.col(PAPER))
        p.drawPath(balloon)
        p.restore()
        parts = [f"{n} {w}" for n, w in s.parts]
        if s.scanning or not s.previewed:
            says = [s.message + ("…" if s.scanning else "!")]
        else:
            says = [parts[0] + "!"] + ([", ".join(parts[1:])] if parts[1:] else [])
        for i, t in enumerate(says):
            big = i == 0
            y = c.y() - (0 if len(says) == 1 else 11 if big else -13)
            kit.write(p, QRectF(c.x() - rx, y - 14, rx * 2, 28), t,
                      kit.fitted(t, self.body, 20 if big else 14, rx * 1.72, True), INK, kit.CENTER)
        # 3: the sound of it
        shape3 = frame(b + gutter, box.right(), slant, 0)
        if s.scanning:
            sound = "ゴゴゴゴ"                          # rumbling, about to happen
        elif s.previewed:
            sound = "ドン！" if s.ready else "ガーン"      # ta-da / oh no
        else:
            sound = "ソワソワ" if s.files else "シーン…"    # fidgeting / silence
        p.save()
        p.setClipPath(shape3)
        p.fillPath(shape3, kit.col(PAPER))
        mid = QPointF((b + gutter + box.right()) / 2, box.center().y())
        if s.previewed and not s.scanning:
            speed_lines(p, box, mid, (w * .1, 30), INK, 52)
        else:
            tone(p, QRectF(b - slant, box.top(), box.right() - b + slant, box.height()), 7, .3, 2.6, across=True)
        f = kit.fitted(sound, self.display, 50, w * .2)
        shake = math.sin(s.clock * 45) * 1.6 if s.scanning else 0
        p.translate(mid.x(), mid.y() + shake)
        p.rotate(-7)
        lettering(p, QPointF(-kit.width_of(sound, f) / 2, f.pixelSize() * .37), sound, f,
                  RED if s.previewed or s.scanning else INK, PAPER, 11)
        p.restore()
        p.setPen(QPen(kit.col(INK), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.MiterJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for sh in (shape, shape2, shape3):
            p.drawPath(sh)

    def drop(self, p, r, hover):
        p.save()
        p.setClipRect(r)
        speed_lines(p, r, r.center(), (r.width() * .47, r.height() * .24), INK, 130 if hover else 90)
        p.restore()

    def row(self, p, r, stub, kind, selected, n):
        if selected:
            p.fillRect(r, kit.col(INK))
        elif kind == "low":
            p.save()
            p.setClipRect(QRectF(stub, r.top(), r.right() - stub, r.height()), Qt.ClipOperation.IntersectClip)
            tone(p, QRectF(stub, r.top(), r.right() - stub, r.height()), 6, 1.3, 1.3, "#8f8f8f")
            p.restore()
        p.fillRect(QRectF(r.left(), r.bottom() - 2, r.width(), 2), kit.col(INK))

    def ink(self, role, kind, selected):
        if selected:
            return PAPER if role in ("name", "match", "source") else "#c9c9c9"
        if role == "name" and kind == "conflict":
            return "#b00a20"
        return INK if role in ("name", "match") else "#5c5c5c"

    def status(self, p, r, kind, text, selected):
        c = r.center()
        if kind == "conflict":
            p.setPen(QPen(kit.col(PAPER if selected else INK), 2))
            p.setBrush(kit.col(RED))
            p.drawPath(burst(c, min(54, r.width() / 2 + 2), min(25, r.height() / 2 + 2)))
            f = kit.fitted(text + "!", self.body, 14, 76, True, 10)
            return kit.write(p, r, text + "!", f, PAPER, kit.CENTER)
        f = kit.fitted(text, self.body, 13, r.width() - 20, True, 10)
        box = QRectF(0, 0, kit.width_of(text, f) + 24, 26)
        box.moveCenter(c)
        solid = kind == "ok"
        p.setPen(QPen(kit.col(PAPER if selected else INK), 2.4))
        p.setBrush(kit.col(INK if solid else PAPER))
        p.drawRoundedRect(box, 13, 13)
        kit.write(p, box, text, f, PAPER if solid else INK, kit.CENTER)

    def arrive(self, p, r, age):
        if age < .5:                                 # slammed onto the page
            p.translate(r.center().x(), r.center().y())
            p.scale(1 + (.5 - age) * .12, 1 + (.5 - age) * .5)
            p.translate(-r.center().x(), -r.center().y())
