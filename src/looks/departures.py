"""Departures: an airport. A yellow sign, and a split-flap board whose letters
flip into place as names are found."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QLinearGradient, QPen

from looks import kit
from looks.base import Look

YELLOW, BLACK = "#ffcc1a", "#101113"
LIGHTS = {"ok": "#43d17a", "low": "#ffb224", "conflict": "#ff5a4d", "error": "#8d939b"}
DRUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def flap(p, r, light="#2a2d32", dark="#1e2024", radius=3):
    """One flap: two halves with the split between them."""
    g = QLinearGradient(r.topLeft(), r.bottomLeft())
    g.setColorAt(0, kit.col(light))
    g.setColorAt(.495, kit.col(dark))
    g.setColorAt(.505, kit.col(light))
    g.setColorAt(1, kit.col(dark))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(r, radius, radius)


class Departures(Look):
    key, name = "departures", "Departures"
    note = "An airport board: letters flip into place as names are found."
    body, display, mono = "Overpass", "Overpass", "Overpass Mono"
    files = ("Overpass-Regular.ttf", "Overpass-Bold.ttf", "OverpassMono-Regular.ttf", "OverpassMono-Bold.ttf")
    size = 13
    banner_h = 80
    margins = (14, 6, 14, 6)
    pad, gap, row_h, arrive_s, drop_h = (12, 9), 3, 46, 0.7, 116
    icons = dict(Look.icons, preview="arrow")
    type = {"source": ("mono", 12, False), "match": ("body", 13, False), "reason": ("body", 11, False),
            "folder": ("body", 11, False), "name": ("body", 13, True), "subs": ("body", 12, False)}
    colors = dict(
        bg="#1f2125", text="#f4f4ef", muted="#a3a8b0", accent=YELLOW, border="#3c4047",
        bar="#141518", bar_border="#2c2f35", surface="#0c0d0f", list_bg="#0c0d0f",
        label_bg="#0c0d0f", tab="#141518", grid="#2c2f35",
        button="#33373d", button_border="#33373d", hover="#454a52", pressed="#555b64",
        selected="#33373d", soft="#22252a", disabled_bg="#26292d", disabled_text="#6c7179",
        preview_bg=YELLOW, preview_hover="#ffdc5e", preview_fg=BLACK,
        rename_bg="#2fb865", rename_hover="#43d17a", rename_fg=BLACK, rename_border="#2fb865",
        rename_dis_bg="#24312a", rename_dis_fg="#5f7a69", rename_dis_border="#24312a",
        remove_bg="#33373d", remove_hover="#454a52", remove_fg="#ff8c82",
        remove_dis_bg="#26292d", remove_dis_fg="#6c7179", remove_dis_border="#26292d",
        undo_bg="#33373d", undo_hover="#454a52", undo_fg="#f4f4ef",
        undo_dis_bg="#26292d", undo_dis_fg="#6c7179", undo_dis_border="#26292d",
        row_ok_bg="#1a1c20", row_ok_fg=LIGHTS["ok"], row_low_bg="#33280f", row_low_fg=LIGHTS["low"],
        row_conflict_bg="#3b1714", row_conflict_fg=LIGHTS["conflict"], row_error_bg="#24272b", row_error_fg="#a3a8b0")
    tokens = dict(r=3, rc=4, bw=2, title_px=15, title="#f4f4ef", title_weight="bold", drop_px=21, on_accent=BLACK,
                  card_border="#0c0d0f", over_canvas="#c9cdd3", remove_border="#33373d", undo_border="#33373d",
                  seg_bg="#33373d", seg_border="#33373d", field="#0c0d0f", head=YELLOW, scroll="#3c4047",
                  nav_hover="#2c2f35", btn_pad="7px 15px")
    qss = """
QHeaderView::section{border-bottom:none;padding:4px 12px;font-weight:normal;font-size:12px}
"""

    def banner(self, p, r, s):
        p.fillRect(r, kit.col(YELLOW))
        sign = QRectF(r.left() + 14, r.center().y() - 27, 54, 54)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kit.col(BLACK))
        p.drawRoundedRect(sign, 5, 5)
        p.save()
        p.translate(sign.center())
        p.rotate(-38)                                # up and away
        kit.draw_icon(p, "arrow", QRectF(-18, -18, 36, 36), YELLOW, 2.4)
        p.restore()
        # Counters on the right, as flaps
        words = ("Ready", "To check", "Conflicts")
        big, small = self.font("mono", 30, True), self.font("body", 12, True)
        x = r.right() - 14
        for i in (2, 1, 0):
            now, before = s.counts[i], s.before[i]
            digits = max(2, len(str(now)))
            w = digits * 31 - 3
            left = x - max(w, kit.width_of(words[i], small))
            for d in range(digits):
                self._digit(p, QRectF(left + d * 31, r.top() + 11, 28, 40), str(before).zfill(digits)[-digits:][d],
                            str(now).zfill(digits)[d], min(1, s.since / .45 - d * .15), big)
            kit.write(p, QRectF(left, r.bottom() - 27, 140, 22), words[i], small, BLACK)
            x = left - 26
        tx = sign.right() + 16
        room = x - tx
        kit.write(p, QRectF(tx, r.top() + 11, room, 36), s.kind, self.font("display", 28, True), BLACK)
        note = s.message if s.scanning or not s.previewed else f"{sum(n for n, _ in s.parts)} files on the board"
        kit.write(p, QRectF(tx, r.top() + 45, room, 22), note, self.font("body", 13), BLACK)

    def _digit(self, p, r, old, new, t, f):
        """A flap turning from old to new (t from 0 to 1)."""
        def half(text, top, squeeze=1.0):
            p.save()
            mid = r.center().y()
            p.translate(0, mid)
            p.scale(1, max(.02, squeeze))
            p.translate(0, -mid)
            p.setClipRect(QRectF(r.x(), r.y() if top else mid, r.width(), r.height() / 2))
            flap(p, r, "#33363c", "#17181b")
            kit.write(p, r, text, f, "#ffffff", kit.CENTER)
            p.restore()
        t = max(0.0, t)
        if t >= 1 or old == new:
            half(new, True), half(new, False)
        else:
            half(new, True), half(old, False)
            half(old, True, 1 - 2 * t) if t < .5 else half(new, False, 2 * t - 1)
        p.setPen(QPen(kit.col("#000000"), 1.4))
        p.drawLine(QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y()))

    def drop(self, p, r, hover):
        box = QRectF(r.center().x() - 42, r.center().y() - 104, 84, 84)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kit.col("#ffdc5e" if hover else YELLOW))
        p.drawRoundedRect(box, 7, 7)
        kit.draw_icon(p, "down", box.adjusted(18, 11, -18, -25), BLACK, 2.3)
        p.setPen(QPen(kit.col(BLACK), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        p.drawLine(QPointF(box.left() + 16, box.bottom() - 14), QPointF(box.right() - 16, box.bottom() - 14))

    def row(self, p, r, stub, kind, selected, n):
        if selected:
            flap(p, r, "#ffd84d", "#ffc400")
        else:
            flap(p, r)
        p.setPen(QPen(kit.col("#0c0d0f", .22 if selected else .55), 1))
        p.drawLine(QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y()))
        p.fillRect(QRectF(stub - 1, r.top(), 2, r.height()), kit.col("#0c0d0f"))
        for x in (r.left(), r.right() - 4):          # the hinges
            p.fillRect(QRectF(x, r.center().y() - 4, 4, 8), kit.col("#0c0d0f"))

    def ink(self, role, kind, selected):
        if selected:
            return BLACK if role in ("name", "match", "source") else "#4a3c00"
        if role == "name":
            return "#ffd94f" if kind != "conflict" else "#ff9b92"
        return {"match": "#f4f4ef", "source": "#d3d6db"}.get(role, "#a3a8b0")

    def status(self, p, r, kind, text, selected):
        f = kit.fitted(text.upper(), self.display, 13, r.width() - 30, True, 10)
        w = kit.width_of(text.upper(), f)
        x = r.center().x() - (w + 17) / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kit.col(BLACK if selected else LIGHTS[kind]))
        p.drawRoundedRect(QRectF(x, r.center().y() - 5, 10, 10), 2, 2)
        kit.write(p, QRectF(x + 17, r.top(), r.width(), r.height()), text.upper(), f, BLACK if selected else LIGHTS[kind])

    def text_at(self, role, text, age, n):
        # Letters settle from left to right, the rest still flips
        settled, step = int(len(text) * age * 1.15), int(age * 14)
        return text[:settled] + "".join(c if not c.isalnum() else DRUM[(i * 7 + step * 5 + n * 3) % len(DRUM)]
                                        for i, c in enumerate(text[settled:], settled))
