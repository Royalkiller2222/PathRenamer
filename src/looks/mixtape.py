"""Mixtape: blank tapes from the eighties. Striped sleeves, new names written by
hand on the label, buttons like the keys of a tape deck, and reels that turn
while names are looked up."""
import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QPainterPath, QPen

from looks import kit
from looks.base import Look

CREAM, PEN, TAPE = "#f7edd3", "#1f3f8f", "#2b2624"
STRIPES = ("#e4502e", "#f08b2c", "#f5c342", "#76b39d")
STICKERS = {"ok": "#76b39d", "low": "#f5c342", "conflict": "#e4502e", "error": "#b9ae98"}


def cassette(p, r, turn, title, title_font):
    """A cassette in r (about 1.58 : 1), its reels turned by turn (radians)."""
    k = r.width() / 158
    p.save()
    p.translate(r.x(), r.y())
    p.scale(k, k)
    p.setPen(QPen(kit.col("#15110f"), 1.5))
    p.setBrush(kit.col(TAPE))
    p.drawRoundedRect(QRectF(0, 0, 158, 100), 7, 7)
    p.setPen(QPen(kit.col("#5b524d"), 1))
    p.drawLine(QPointF(6, 1.8), QPointF(152, 1.8))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(kit.col("#6d635d"))
    for x, y in ((7, 7), (151, 7), (7, 93), (151, 93)):
        p.drawEllipse(QPointF(x, y), 2, 2)
    label = QRectF(12, 9, 134, 66)
    p.setClipPath(kit.rounded(label, 4))
    p.fillRect(label, kit.col(CREAM))
    for i, c in enumerate(STRIPES):
        p.fillRect(QRectF(12, 47 + i * 7, 134, 7), kit.col(c))
    p.setClipping(False)
    p.setPen(QPen(kit.col("#c9b98f"), .8))
    p.drawLine(QPointF(20, 28), QPointF(138, 28))
    kit.write(p, QRectF(20, 9, 118, 21), title, title_font, PEN, kit.CENTER)
    window = QRectF(33, 34, 92, 29)
    p.setPen(QPen(kit.col("#15110f"), 1.2))
    p.setBrush(kit.col("#3a3330"))
    p.drawRoundedRect(window, 14.5, 14.5)
    p.setClipPath(kit.rounded(window.adjusted(1, 1, -1, -1), 13.5))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(kit.col("#7a4a2c"))
    p.drawEllipse(QPointF(48, 48.5), 23, 23)         # the tape on the full reel
    p.drawEllipse(QPointF(110, 48.5), 14.5, 14.5)
    p.setClipping(False)
    for x in (48, 110):
        p.setBrush(kit.col("#fffaf0"))
        p.drawEllipse(QPointF(x, 48.5), 10, 10)
        p.setPen(QPen(kit.col(TAPE), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        for i in range(6):
            a = turn + math.tau * i / 6
            p.drawLine(QPointF(x + math.cos(a) * 5.4, 48.5 + math.sin(a) * 5.4),
                       QPointF(x + math.cos(a) * 9.6, 48.5 + math.sin(a) * 9.6))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kit.col(TAPE))
        p.drawEllipse(QPointF(x, 48.5), 4.4, 4.4)
    p.setPen(QPen(kit.col("#4a423e"), 1.2))
    p.setBrush(kit.col("#221d1b"))
    p.drawPath(kit.polygon((32, 100), (37, 80), (121, 80), (126, 100)))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(kit.col("#0e0b0a"))
    for x in (50, 79, 108):
        p.drawEllipse(QPointF(x, 91), 3, 3)
    p.restore()


class Mixtape(Look):
    key, name = "mixtape", "Mixtape"
    note = "Blank tapes from the eighties: new names are written on the label by hand."
    body, display, mono = "Rubik", "Shrikhand", "Rubik"
    hand = "Kalam"
    files = ("Shrikhand-Regular.ttf", "Rubik-Regular.ttf", "Rubik-Bold.ttf", "Kalam-Bold.ttf")
    size, light = 13, True
    banner_h = 118
    margins = (18, 8, 18, 8)
    pad, gap, row_h, arrive_s, drop_h = (12, 6), 0, 48, 0.6, 142
    icons = {"preview": "play", "rename": "record", "undo": "rewind", "remove": "eject", "browse": "folder"}
    type = {"source": ("body", 13, False), "match": ("body", 13, False), "reason": ("body", 12, False),
            "folder": ("body", 12, False), "name": ("hand", 17, True), "subs": ("body", 12, False)}
    colors = dict(
        bg="#1d5f66", text="#2b2624", muted="#6a5f50", accent="#cc3f20", border="#cbb98c",
        bar="#174c52", bar_border="#174c52", surface=CREAM, list_bg=CREAM,
        label_bg="#fffaf0", tab="#ead9ae", grid="#dccb9f",
        button="#fffaf0", button_border="#b9a677", hover="#ffffff", pressed="#ead9ae",
        selected="#ffe36e", soft="#efe0b8", disabled_bg="#e6d9b6", disabled_text="#9c8f74",
        preview_bg="#f5c342", preview_hover="#ffd566", preview_fg="#2b2624",
        rename_bg="#cc3f20", rename_hover="#d24425", rename_fg="#ffffff", rename_border="#a8341a",
        rename_dis_bg="#c9b9a0", rename_dis_fg="#857862", rename_dis_border="#a89a7d",
        remove_bg="#fffaf0", remove_hover="#ffffff", remove_fg="#b2331a",
        remove_dis_bg="#e6d9b6", remove_dis_fg="#9c8f74", remove_dis_border="#b9a677",
        undo_bg="#fffaf0", undo_hover="#ffffff", undo_fg="#2b2624",
        undo_dis_bg="#e6d9b6", undo_dis_fg="#9c8f74", undo_dis_border="#b9a677",
        row_ok_bg=CREAM, row_ok_fg="#1f5b49", row_low_bg="#fbe29a", row_low_fg="#6b4a00",
        row_conflict_bg="#f6c1ae", row_conflict_fg="#9a2b13", row_error_bg="#e0d6bf", row_error_fg="#5b5244")
    tokens = dict(r=6, rc=12, title_px=21, title="#e4502e", drop_px=20, on_accent="#ffffff", field="#fffaf0",
                  over_canvas="#f1e5c6", link="#ffd566", bar_text="#f1e5c6", nav_hover="#1d5f66",
                  remove_border="#b9a677", undo_border="#b9a677", preview_border="#b98a12", scroll="#cbb98c",
                  group_bg=CREAM, card_border="#174c52", seg_border="#b9a677")
    # Buttons are keys: a thick lower edge that goes down when pressed
    qss = """
QMainWindow{background:#1d5f66}
QDialog,#classicRoot{background:#efe2bd}
QPushButton{border-bottom-width:4px;padding:6px 15px 5px 15px}
QPushButton:pressed,#modernRoot QPushButton#seg:checked{border-bottom-width:1px;margin-top:3px}
#modernRoot QPushButton#seg{background:#fffaf0;color:#2b2624;padding:6px 15px 5px 15px}
#modernRoot QPushButton#seg:checked{background:#cc3f20;color:#ffffff;border-color:#a8341a}
#modernRoot QPushButton#flat,#modernRoot QPushButton#link{border-bottom-width:1px;margin:0}
#modernRoot QFrame#topBar QPushButton#flat:hover{color:#2b2624}
QGroupBox{margin-top:30px}
QHeaderView::section{padding:4px 12px;font-weight:normal;border-bottom:2px solid #e4502e}
QMenuBar::item:selected{background:#cc3f20}
"""

    def banner(self, p, r, s):
        # Stripes run along the bottom and swing up at the right
        band, left = 13, r.left() + 90
        base = r.bottom() - 10
        turn = QPointF(r.right() - 190, base)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i, c in enumerate(STRIPES):
            p.setPen(QPen(kit.col(c), band + .8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            y, rad = base - (3.5 - i) * band, 46 + i * band
            path = QPainterPath(QPointF(left, y))
            path.lineTo(turn.x(), y)
            path.arcTo(QRectF(turn.x() - rad, y - 2 * rad, 2 * rad, 2 * rad), 270, 90)
            path.lineTo(turn.x() + rad, r.top() - 40)
            p.drawPath(path)
        p.save()
        tape = QRectF(r.left() + 20, r.top() + 10, 158, 100)
        p.translate(tape.center())
        p.rotate(-3)
        p.translate(-tape.center())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kit.col("#0d3338", .55))
        p.drawRoundedRect(tape.translated(3, 5), 7, 7)
        cassette(p, tape, s.clock * 3.2, s.kind, kit.font(self.hand, 16, True))
        p.restore()
        tx = tape.right() + 24
        room = turn.x() - tx - 6
        if s.scanning or not s.previewed:
            title, rest = s.message, ""
        else:
            title, rest = f"{s.ready} ready to go" if s.ready else "Nothing is ready yet", \
                "  ·  ".join(f"{n} {w}" for n, w in s.parts if w != "ready")
        f = kit.fitted(title, self.display, 35, room, smallest=16)
        kit.write(p, QRectF(tx, r.top() + 4, room, 48), title, f, "#fffaf0")
        if rest:
            w = kit.width_of(title, f) + 22
            if room - w > 140:
                kit.write(p, QRectF(tx + w, r.top() + 11, room - w, 40), rest, kit.font(self.hand, 18, True), "#ffd566")

    def drop(self, p, r, hover):
        w = min(200, r.width() - 60)
        tape = QRectF(r.center().x() - w / 2, r.center().y() - 38 - w * .5, w, w * .633)
        p.save()
        p.translate(tape.center())
        p.rotate(3 if hover else -4)
        p.translate(-tape.center())
        cassette(p, tape, .5 if hover else 0, "my downloads", kit.font(self.hand, 15, True))
        p.restore()

    def row(self, p, r, stub, kind, selected, n):
        if selected:                                 # a highlighter stroke
            top, low = r.top() + 4, r.bottom() - 5
            p.fillPath(kit.polygon((r.left() + 3, top + 2), (r.right() - 2, top - 1), (r.right() - 5, low - 1),
                                   (r.left(), low + 2)), kit.col("#ffe36e"))
        p.setPen(QPen(kit.col("#a9bfcf"), 1.2))       # the label's blue line
        p.drawLine(QPointF(r.left(), r.bottom() - 1), QPointF(r.right(), r.bottom() - 1))

    def ink(self, role, kind, selected):
        if role == "name":
            return "#b2331a" if kind == "conflict" else PEN
        return "#2b2624" if role == "match" else "#6b604f"

    def status(self, p, r, kind, text, selected):
        f = kit.fitted(text, self.body, 13, r.width() - 34, True, 10)
        w = kit.width_of(text, f)
        x = r.center().x() - (w + 27) / 2
        spot = QRectF(x, r.center().y() - 10, 20, 20)
        p.setPen(QPen(kit.col("#2b2624", .25), 1))
        p.setBrush(kit.col(STICKERS[kind]))
        p.drawEllipse(spot)
        kit.draw_icon(p, {"ok": "check", "conflict": "cross"}.get(kind, "warn"), spot.adjusted(4, 4, -4, -4),
                      "#ffffff" if kind == "conflict" else "#2b2624", 2.6)
        kit.write(p, QRectF(x + 27, r.top(), r.width(), r.height()), text, f, self.colors[f"row_{kind}_fg"])

    def text_at(self, role, text, age, n):
        return text[:max(1, int(len(text) * age))] if role == "name" else text       # written by hand
