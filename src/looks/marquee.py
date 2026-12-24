"""Marquee: the front of an old cinema. Velvet curtains, a lit sign with bulbs
that run while names are looked up, and every file is a ticket."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QLinearGradient, QPainterPath, QPen, QRadialGradient

from looks import kit
from looks.base import Look

TICKETS = {"ok": "#fbeecb", "low": "#f8cf6a", "conflict": "#f1a493", "error": "#cdbfae"}


def ticket(r, stub, bite=7):
    """A ticket: bites at both ends and where the stub tears off."""
    path = kit.rounded(r, 5)
    for x, y in ((r.left(), r.center().y()), (r.right(), r.center().y()), (stub, r.top()), (stub, r.bottom())):
        hole = QPainterPath()
        size = bite if x in (r.left(), r.right()) else bite - 2
        hole.addEllipse(QPointF(x, y), size, size)
        path = path.subtracted(hole)
    return path


class Marquee(Look):
    key, name = "marquee", "Marquee"
    note = "An old cinema front: a lit sign with running bulbs, and your files as tickets."
    body, display, mono = "Barlow", "Bebas Neue", "Barlow"
    files = ("BebasNeue-Regular.ttf", "Barlow-Regular.ttf", "Barlow-Bold.ttf")
    size = 14
    banner_h = 104
    margins = (18, 10, 18, 8)
    pad, gap, row_h, arrive_s, drop_h = (13, 8), 5, 46, 0.35, 120
    type = {"source": ("body", 13, False), "match": ("body", 14, False), "reason": ("body", 12, False),
            "folder": ("body", 12, False), "name": ("body", 15, True), "subs": ("body", 13, False)}
    colors = dict(
        bg="#2a0a13", text="#fbeecb", muted="#c79f8a", accent="#f4b942", border="#7d4a24",
        bar="#17050a", bar_border="#3f1420", surface="#1c060d", list_bg="#1c060d",
        label_bg="#1c060d", tab="#1c060d", grid="#3f1420",
        button="#3d0f1b", button_border="#8c5a2c", hover="#561626", pressed="#6d1c30",
        selected="#5a1728", soft="#330c17", disabled_bg="#260911", disabled_text="#80564c",
        preview_bg="#d0233c", preview_hover="#e6374f", preview_fg="#fff6e0",
        rename_bg="#f4b942", rename_hover="#ffcf69", rename_fg="#2a0a13", rename_border="#f4b942",
        rename_dis_bg="#3a1a16", rename_dis_fg="#94694a", rename_dis_border="#55301f",
        remove_bg="#2a0a13", remove_hover="#561626", remove_fg="#f1a493",
        remove_dis_bg="#260911", remove_dis_fg="#80564c", remove_dis_border="#4a1f26",
        undo_bg="#2a0a13", undo_hover="#561626", undo_fg="#fbeecb",
        undo_dis_bg="#260911", undo_dis_fg="#80564c", undo_dis_border="#4a1f26",
        row_ok_bg="#1c060d", row_ok_fg="#fbeecb", row_low_bg="#4a3413", row_low_fg="#f8cf6a",
        row_conflict_bg="#5a1b1b", row_conflict_fg="#f1a493", row_error_bg="#33262a", row_error_fg="#cdbfae")
    tokens = dict(r=5, rc=8, title_px=21, title="#f4b942", drop_px=34, on_accent="#2a0a13", over_canvas="#f0cfa6",
                  seg_bg="#1c060d", bar_text="#e9c9a8", head="#c79f8a", scroll="#7d4a24", btn_pad="8px 17px",
                  nav_hover="#330c17", size=14)
    qss = """
QHeaderView::section{border-bottom:none;padding:4px 13px;font-weight:normal}
#modernRoot QPushButton#seg,QPushButton#btn_rename,QPushButton#btn_preview{font-family:'Bebas Neue';font-weight:normal;font-size:19px;padding:5px 18px}
QDialog#settingsModern QListWidget#settingsNav{font-family:'Bebas Neue';font-size:19px}
"""

    def canvas(self, p, r):
        p.fillRect(r, kit.col("#2a0a13"))
        fold = 74                                    # velvet: soft vertical folds
        x = r.left() - 20
        while x < r.right():
            g = QLinearGradient(x, 0, x + fold, 0)
            for at, c in ((0, "#1d060c"), (.28, "#4c1322"), (.45, "#5b1829"), (.7, "#370d18"), (1, "#1d060c")):
                g.setColorAt(at, kit.col(c))
            p.fillRect(QRectF(x, r.top(), fold + 1, r.height()), g)
            x += fold
        shade = QLinearGradient(0, r.top(), 0, r.bottom())
        shade.setColorAt(0, kit.col("#17050a", .85))
        shade.setColorAt(.35, kit.col("#17050a", .1))
        shade.setColorAt(1, kit.col("#17050a", .55))
        p.fillRect(r, shade)

    def banner(self, p, r, s):
        box = r.adjusted(18, 12, -18, -2)
        p.setPen(QPen(kit.col("#a86d2e"), 2))
        p.setBrush(kit.col("#17050a"))
        p.drawRoundedRect(box, 9, 9)
        # Bulbs run around the sign while names are looked up
        ring = box.adjusted(10, 9, -10, -9)
        nx, ny = max(4, round(ring.width() / 21)), 3
        spots = [(ring.left() + ring.width() * i / nx, ring.top()) for i in range(nx)] + \
                [(ring.right(), ring.top() + ring.height() * i / ny) for i in range(ny)] + \
                [(ring.right() - ring.width() * i / nx, ring.bottom()) for i in range(nx)] + \
                [(ring.left(), ring.bottom() - ring.height() * i / ny) for i in range(ny)]
        p.setPen(Qt.PenStyle.NoPen)
        for i, (x, y) in enumerate(spots):
            on = not s.scanning or (i - int(s.clock * 11)) % 4 < 2
            if on:
                glow = QRadialGradient(x, y, 9)
                glow.setColorAt(0, kit.col("#ffcf69", .75))
                glow.setColorAt(1, kit.col("#ffcf69", 0))
                p.setBrush(glow)
                p.drawEllipse(QPointF(x, y), 9, 9)
            p.setBrush(kit.col("#fff3cf" if on else "#6b3f22"))
            p.drawEllipse(QPointF(x, y), 3.3, 3.3)
        # The lit panel with its letter rails
        lit = box.adjusted(20, 18, -20, -18)
        light = QRadialGradient(lit.center(), lit.width() * .55)
        light.setColorAt(0, kit.col("#fffbea"))
        light.setColorAt(1, kit.col("#ffe3a1"))
        p.setBrush(light)
        p.drawRect(lit)
        plate_f = self.font("display", 38)
        plate = QRectF(lit.x(), lit.y(), kit.width_of(s.kind.upper(), plate_f) + 40, lit.height())
        p.fillRect(plate, kit.col("#c51f38"))
        kit.write(p, plate.adjusted(0, 4, 0, 0), s.kind.upper(), plate_f, "#fff6e0", kit.CENTER)
        p.setPen(QPen(kit.col("#caa566"), 1))
        for y in (lit.top() + 5, lit.bottom() - 5):
            p.drawLine(QPointF(plate.right(), y), QPointF(lit.right(), y))
        words = [(str(n), w.upper()) for n, w in s.parts] if s.previewed and not s.scanning else [("", s.message.upper())]
        room = lit.right() - plate.right() - 40
        px, space = 42, 30
        while px > 20:
            f = self.font("display", px, spacing=1)
            total = sum(kit.width_of(n, f) + (9 if n else 0) + kit.width_of(w, f) for n, w in words) + space * (len(words) - 1)
            if total <= room:
                break
            px -= 1
        x = plate.right() + 20 + (room - total) / 2
        line = QRectF(x, lit.y() + 4, 2000, lit.height())
        for n, w in words:
            for t, c, after in ((n, "#c51f38", 9), (w, "#24100f", space)):
                if t:
                    line.moveLeft(x)
                    kit.write(p, line, t, f, c)
                    x += kit.width_of(t, f) + after

    def panel(self, p, r, name):
        if name in ("topBar", "actionBar"):
            return
        p.setPen(QPen(kit.col("#a86d2e", .45), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(4.5, 4.5, -4.5, -4.5), 5, 5)

    def drop(self, p, r, hover):
        # Two spotlights meet on a blank ticket
        p.setPen(Qt.PenStyle.NoPen)
        mid = QPointF(r.center().x(), r.center().y() - 62)
        for x in (r.left(), r.right()):
            beam = kit.polygon((x, r.top()), (mid.x() - 92, mid.y() + 62), (mid.x() + 92, mid.y() + 62))
            g = QLinearGradient(QPointF(x, r.top()), mid)
            g.setColorAt(0, kit.col("#ffcf69", .34 if hover else .22))
            g.setColorAt(1, kit.col("#ffcf69", .05))
            p.fillPath(beam, g)
        pool = QRectF(mid.x() - 92, mid.y() + 50, 184, 24)
        p.setBrush(kit.col("#ffcf69", .2 if hover else .13))
        p.drawEllipse(pool)
        t = QRectF(mid.x() - 78, mid.y() - 34, 156, 68)
        p.save()
        p.translate(t.center())
        p.rotate(-5)
        p.translate(-t.center())
        p.fillPath(ticket(t, t.right() - 44, 8), kit.col("#fbeecb" if hover else "#f4b942"))
        kit.write(p, t.adjusted(8, 5, -44, 0), "ADMIT", self.font("display", 36), "#2a0a13", kit.CENTER)
        p.setPen(QPen(kit.col("#2a0a13", .6), 1.4, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(t.right() - 44, t.top() + 10), QPointF(t.right() - 44, t.bottom() - 10))
        kit.draw_icon(p, "down", QRectF(t.right() - 33, t.center().y() - 11, 22, 22), "#c51f38", 2.2)
        p.restore()

    def row(self, p, r, stub, kind, selected, n):
        r = r.adjusted(2, 0, -2, 0)
        shape = ticket(r, stub)
        p.fillPath(shape, kit.col("#fffdf3" if selected and kind == "ok" else TICKETS[kind]))
        if selected:
            p.save()
            p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
            p.setPen(QPen(kit.col("#d0233c"), 6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(shape)
            p.restore()
        p.setPen(QPen(kit.col("#2a0a13", .45), 1.3, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(stub, r.top() + 8), QPointF(stub, r.bottom() - 8))

    def ink(self, role, kind, selected):
        return "#2a0a13" if role in ("name", "match") else "#5e3d31"

    def status(self, p, r, kind, text, selected):
        color = {"ok": "#2a0a13", "low": "#2a0a13", "conflict": "#8f1022", "error": "#5b4a44"}[kind]
        kit.write(p, r.adjusted(0, 2, 0, 0), text.upper(), kit.fitted(text.upper(), self.display, 21, r.width() - 8),
                  color, kit.CENTER)

    def arrive(self, p, r, age):
        p.setOpacity(min(1, age * 1.6))              # tickets slide out of the machine
        p.translate(-(1 - age) ** 3 * 90, 0)
