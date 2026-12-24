"""Dusk: the quiet, modern one. The sky just after sunset, see-through panels,
round corners and a ring that shows how much is ready."""
import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QLinearGradient, QPen, QRadialGradient

from looks import kit
from looks.base import Look, pill

MINT, AMBER, CORAL, MIST = "#7ee0c0", "#ffd27a", "#ff8f86", "#9fb2c4"
TONES = {"ok": MINT, "low": AMBER, "conflict": CORAL, "error": MIST}


class Dusk(Look):
    key, name = "dusk", "Dusk"
    note = "Calm and modern: an evening sky, soft glass panels and a ring of progress."
    body, display, mono = "Figtree", "Outfit", "Figtree"
    files = ("Outfit-Regular.ttf", "Outfit-Bold.ttf", "Figtree-Regular.ttf", "Figtree-Bold.ttf")
    size = 14
    banner_h = 104
    margins = (20, 8, 20, 6)
    pad, gap, row_h, arrive_s, drop_h = (12, 8), 4, 46, 0.4, 108
    type = {"source": ("body", 13, False), "match": ("body", 14, False), "reason": ("body", 12, False),
            "folder": ("body", 12, False), "name": ("body", 14, True), "subs": ("body", 13, False)}
    colors = dict(
        bg="#14283a", text="#f2f5f7", muted="#a9bccb", accent="#ffb08a", border="#35506a",
        bar="#0d1b28", bar_border="#0d1b28", surface="#1b3449", list_bg="#1b3449",
        label_bg="#1b3449", tab="#1b3449", grid="#2a4359",
        button="#29455d", button_border="#29455d", hover="#365a78", pressed="#1f3a50",
        selected="#38566f", soft="#223e55", disabled_bg="#1c3347", disabled_text="#6d8498",
        preview_bg="#f2f5f7", preview_hover="#ffffff", preview_fg="#14283a",
        rename_bg="#ffb08a", rename_hover="#ffc3a4", rename_fg="#3a160a", rename_border="#ffb08a",
        rename_dis_bg="#3a3f4c", rename_dis_fg="#8b8f9b", rename_dis_border="#3a3f4c",
        remove_bg="#29455d", remove_hover="#365a78", remove_fg="#ffb3ac",
        remove_dis_bg="#1c3347", remove_dis_fg="#6d8498", remove_dis_border="#1c3347",
        undo_bg="#29455d", undo_hover="#365a78", undo_fg="#f2f5f7",
        undo_dis_bg="#1c3347", undo_dis_fg="#6d8498", undo_dis_border="#1c3347",
        row_ok_bg="#1b3449", row_ok_fg=MINT, row_low_bg="#3f3a32", row_low_fg=AMBER,
        row_conflict_bg="#452f3a", row_conflict_fg=CORAL, row_error_bg="#2a3d4e", row_error_fg=MIST)
    tokens = dict(r=16, rc=20, title_px=18, drop_px=25, on_accent="#3a160a", card_bg="rgba(11,24,37,162)",
                  card_border="rgba(255,255,255,26)", field="rgba(8,18,28,150)", border="rgba(255,255,255,40)",
                  remove_border="transparent", undo_border="transparent", rename_border="transparent",
                  button_border="transparent", rename_dis_border="transparent", remove_dis_border="transparent",
                  undo_dis_border="transparent", button="rgba(255,255,255,32)", hover="rgba(255,255,255,56)",
                  pressed="rgba(255,255,255,24)", undo_bg="rgba(11,24,37,130)", undo_hover="rgba(11,24,37,190)",
                  remove_bg="rgba(11,24,37,130)", remove_hover="rgba(11,24,37,190)",
                  soft="rgba(255,255,255,16)", selected="rgba(255,176,138,56)", over_canvas="#dbe4ec",
                  seg_border="transparent", seg_bg="rgba(255,255,255,22)", scroll="rgba(255,255,255,50)",
                  disabled_bg="rgba(255,255,255,12)", undo_dis_bg="rgba(11,24,37,80)",
                  remove_dis_bg="rgba(11,24,37,80)", rename_dis_bg="rgba(11,24,37,80)",
                  disabled_text="#8398ab", undo_dis_fg="#b3a9ab", remove_dis_fg="#b3a9ab", rename_dis_fg="#b3a9ab",
                  grid="transparent", group_bg="rgba(255,255,255,10)", nav_hover="#1b3449", btn_pad="8px 16px",
                  input_pad="8px 14px", label_bg="rgba(8,18,28,150)")
    qss = """
QPushButton#btn_rename{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #ffc9a3,stop:1 #ff9a7a)}
QPushButton#btn_rename:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #ffdcc0,stop:1 #ffb092)}
QPushButton#btn_rename:disabled{background:rgba(11,24,37,80)}
QTextEdit,QTextBrowser,QListWidget{border-radius:12px}
QListWidget::item{border-radius:11px}
QToolTip,QMenu,QComboBox QAbstractItemView{border-color:#35506a}
QHeaderView::section{padding:4px 12px;border-bottom:none;font-weight:normal}
"""

    def canvas(self, p, r):
        sky = QLinearGradient(0, r.top(), 0, r.bottom())
        for at, c in ((0, "#0f2233"), (.42, "#1b3f57"), (.74, "#4a5469"), (.92, "#8d5a56"), (1, "#a8644f")):
            sky.setColorAt(at, kit.col(c))
        p.fillRect(r, sky)
        glow = QRadialGradient(QPointF(r.right() - r.width() * .16, r.bottom() + 40), r.width() * .5)
        for at, a in ((0, .85), (.25, .42), (.6, .12), (1, 0)):
            glow.setColorAt(at, kit.col("#ffb27a", a))
        p.fillRect(r, glow)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(70):                          # the first stars
            x, y = (math.sin(i * 127.1) * 43758.5) % 1, (math.sin(i * 311.7) * 24634.6) % 1
            p.setBrush(kit.col("#ffffff", .7 * (1 - y) * (.3 + .7 * ((i * 37) % 10) / 10)))
            size = .6 + .7 * ((i * 53) % 10) / 10
            p.drawEllipse(QPointF(r.left() + x * r.width(), r.top() + y * r.height() * .3), size, size)

    def banner(self, p, r, s):
        if s.scanning or not s.previewed:
            title = s.message
            rest = {True: "The preview fills in as names are found",
                    False: "Press Preview to see their new names" if s.files else "Then press Preview to see their new names"}[s.scanning]
        else:
            title = f"{s.ready} ready to rename" if s.ready else "Nothing is ready yet"
            rest = "  ·  ".join(f"{n} {w}" for n, w in s.parts if w != "ready") or "Everything looks good"
        ring = QRectF(r.right() - 20 - 76, r.top() + 17, 72, 72)
        room = ring.left() - r.left() - 60
        kit.write(p, QRectF(r.left() + 24, r.top() + 15, room, 48), title, self.font("display", 36), "#ffffff")
        kit.write(p, QRectF(r.left() + 25, r.top() + 60, room, 26), rest, self.font("body", 15), "#ffc4a6")
        self._ring(p, ring, s)

    def _ring(self, p, r, s, width=8):
        """The share that is ready, to check and in conflict."""
        r = r.adjusted(width / 2, width / 2, -width / 2, -width / 2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(kit.col("#ffffff", .14), width))
        p.drawEllipse(r)
        parts = [(s.ready, MINT), (s.check, AMBER), (s.conflicts, CORAL), (s.errors, MIST)]
        total = sum(n for n, _ in parts)
        if s.scanning:
            total, parts = max(s.total, 1), [(s.done, "#ffb08a")]
            p.setPen(QPen(kit.col("#ffb08a", .35), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, int(-s.clock * 200 % 360 * 16), 50 * 16)
        shown = [(n, c) for n, c in parts if n]
        at, free = 90.0, 9 if len(shown) > 1 else 0
        grown = min(1, s.since / .6) if not s.scanning else 1
        for n, c in shown:
            size = 360 * n / total * (1 - (1 - grown) ** 3)
            p.setPen(QPen(kit.col(c), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap if free else Qt.PenCapStyle.RoundCap))
            p.drawArc(r, int((at - free / 2) * 16), -int(max(1, size - free) * 16))
            at -= size
        count = s.done if s.scanning else (total if s.previewed else s.files)
        if count or s.files:
            kit.write(p, r, str(count), self.font("display", 25, True), "#ffffff", kit.CENTER)
        else:
            kit.draw_icon(p, "down", QRectF(r.center().x() - 11, r.center().y() - 11, 22, 22), "#ffc4a6", 1.6)

    def drop(self, p, r, hover):
        c = QPointF(r.center().x(), r.center().y() - 58)
        glow = QRadialGradient(c, 120)
        glow.setColorAt(0, kit.col("#ffb08a", .42 if hover else .26))
        glow.setColorAt(1, kit.col("#ffb08a", 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(c, 120, 120)
        p.setBrush(kit.col("#ffb08a" if hover else "#ffc4a6"))
        p.drawEllipse(c, 37, 37)
        kit.draw_icon(p, "down", QRectF(c.x() - 15, c.y() - 15, 30, 30), "#3a160a", 1.7)

    def row(self, p, r, stub, kind, selected, n):
        p.setPen(QPen(kit.col("#ffb08a"), 1.4) if selected else Qt.PenStyle.NoPen)
        fill = kit.col("#ffb08a", .2) if selected else kit.col(TONES[kind], .13) if kind in ("low", "conflict") \
            else kit.col("#ffffff", .055)
        p.setBrush(fill)
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 13, 13)

    def ink(self, role, kind, selected):
        return "#ffffff" if role == "name" else "#dfe7ee" if role == "match" else "#a9bccb" if not selected else "#d5dfe8"

    def status(self, p, r, kind, text, selected):
        pill(p, r, text, kit.fitted(text, self.body, 13, r.width() - 40, True, 10), TONES[kind],
             kit.col(TONES[kind], .16), dot=TONES[kind], height=26)

    def arrive(self, p, r, age):
        p.setOpacity(age)
        p.translate(0, (1 - age) ** 2 * 14)
