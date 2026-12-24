"""What a style is: colours, fonts, a stylesheet, and the parts it draws itself.

The class attributes and methods below are the whole contract. A style lives in
its own file and is listed in looks/__init__.py; everything else (the header,
the preview rows, the buttons) asks it how to look."""
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QPainter

from looks import kit


class Look:
    key = name = note = ""
    colors = {}                  # every role of themes.ROLES, as "#rrggbb"
    body = display = mono = ""   # font families
    files = ()                   # their files in looks/fonts
    size = 13                    # text size
    tokens = {}                  # numbers and colours for the stylesheet template
    qss = ""                     # this style's own rules, after the shared ones
    light = False                # a light window (dark check marks and arrows)

    banner_h = 88                # height of the header
    margins = (16, 12, 16, 10)   # around the panes
    shares = (0.21, 0.18, 0.42, 0.08, 0.11)     # of the preview's width, per column
    pad = (12, 9)                # inside a preview cell
    gap = 0                      # between preview rows
    row_h = 44                   # the lowest preview row
    arrive_s = 0.0               # how long a new row takes to appear (0: at once)
    drop_h = 0                   # room for a picture above "Drop files here"
    drop_full = False            # the picture fills the whole pane instead
    details_h = 176              # the highest details panel
    icons = {"preview": "refresh", "rename": "check", "undo": "undo", "remove": "cross", "browse": "folder"}
    # Fonts of the preview's texts: role -> (family attribute, size, bold)
    type = {"source": ("body", 13, False), "match": ("body", 13, True), "reason": ("body", 12, False),
            "folder": ("body", 12, False), "name": ("body", 14, True), "subs": ("body", 12, False)}

    def load(self):
        for f in self.files:
            kit.add_font(f)

    def font(self, family, px, bold=False, spacing=0.0):
        return kit.font(getattr(self, family), px, bold, spacing)

    def button_icon(self, role):
        """The icon of a main button; Preview and Rename have their own text colours."""
        fg = {"preview": "preview_fg", "rename": "rename_fg", "remove": "remove_fg", "undo": "undo_fg"}
        off = {"rename": "rename_dis_fg", "remove": "remove_dis_fg", "undo": "undo_dis_fg"}
        return kit.icon(self.icons[role], self.colors[fg.get(role, "text")], self.colors[off.get(role, "disabled_text")])

    def stylesheet(self, density="comfortable"):
        tone = "dark" if self.light else "light"
        img = {n: (kit.HERE / "img" / f"{n}-{tone}.png").as_posix() for n in ("check", "down", "up")}
        on = "light" if self.tokens.get("on_accent", "#000000").lower() in ("#ffffff", "#fff") else "dark"
        c = self.colors
        values = dict(c, r=6, rc=10, bw=1, size=self.size, title_px=16, title_weight="normal", drop_px=26,
                      on_accent="#000000", input_pad="7px 10px", btn_pad="8px 16px", field=c["surface"],
                      group_bg="transparent", card_bg=c["surface"], card_border=c["border"], title=c["text"],
                      head=c["muted"], scroll=c["border"], bar_text=c["text"], nav_hover=c["hover"],
                      selected_text=c["text"], over_canvas=c["muted"], link=c["accent"], seg_bg="transparent",
                      seg_border=c["button_border"], preview_border=c["preview_bg"], remove_border=c["remove_fg"],
                      undo_border=c["undo_fg"], tab_text=c["muted"], **img)
        values.update(check=(kit.HERE / "img" / f"check-{on}.png").as_posix())
        values.update(self.tokens, body=self.body, display=self.display,
                      list_pad="4px 10px" if density == "compact" else "8px 10px")
        return SHEET % values + self.qss % values

    # ── Parts a style can draw (rect r, painter p with antialiasing on) ──
    def canvas(self, p, r):
        """Behind everything in the window."""
        p.fillRect(r, kit.col(self.colors["bg"]))

    def panel(self, p, r, name):
        """On top of a pane ("files", "preview", "details", "topBar", "actionBar")."""

    def banner(self, p, r, s):
        """The header. s: see widgets.State."""

    def drop(self, p, r, hover):
        """Behind the texts of the empty file list."""

    def row(self, p, r, stub, kind, selected, n):
        """One preview row; stub is where its Status column starts."""
        if selected:
            p.fillRect(r, kit.col(self.colors["selected"]))

    def ink(self, role, kind, selected):
        """The colour of a text in the preview."""
        return self.colors["muted" if role in ("source", "folder", "reason", "subs") else "text"]

    def status(self, p, r, kind, text, selected):
        """The Status cell."""
        kit.write(p, r, text, self.font("body", 13, True), self.colors[f"row_{kind}_fg"], kit.CENTER)

    def arrive(self, p, r, age):
        """Move or fade a row that is appearing; age goes from 0 to 1."""

    def text_at(self, role, text, age, n):
        """The text of a row that is appearing."""
        return text


def pill(p, r, text, f, fg, bg, border=None, dot=None, height=24):
    """A rounded label in the middle of r, with an optional coloured dot."""
    w = min(r.width() - 4, kit.width_of(text, f) + 22 + (13 if dot else 0))
    box = QRectF(r.center().x() - w / 2, r.center().y() - height / 2, w, height)
    p.setPen(kit.QPen(kit.col(border), 1.2) if border else Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawRoundedRect(box, height / 2, height / 2)
    if dot:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kit.col(dot))
        p.drawEllipse(QRectF(box.x() + 10, box.center().y() - 3.5, 7, 7))
        box.adjust(13, 0, 0, 0)
    kit.write(p, box, text, f, fg, kit.CENTER)


def smooth(p):
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                     | QPainter.RenderHint.SmoothPixmapTransform)


# The rules every style shares; %(name)s comes from its colours and tokens.
SHEET = """
QWidget{color:%(text)s;font-family:'%(body)s','Segoe UI',Arial,sans-serif;font-size:%(size)spx}
QMainWindow,QDialog{background:%(bg)s}
QLabel,QCheckBox,QRadioButton,QStackedWidget,QScrollArea,QSplitter{background:transparent}
QScrollArea>QWidget>QWidget{background:transparent}
QToolTip{background:%(surface)s;color:%(text)s;border:1px solid %(border)s;padding:5px 7px}
QMenuBar{background:%(bar)s;color:%(bar_text)s;padding:2px 8px}
QMenuBar::item{background:transparent;padding:5px 10px;border-radius:%(r)spx}
QMenuBar::item:selected{background:%(accent)s;color:%(on_accent)s}
QMenu{background:%(surface)s;border:%(bw)spx solid %(border)s;padding:5px}
QMenu::item{background:transparent;padding:7px 26px 7px 28px}
QMenu::item:selected{background:%(accent)s;color:%(on_accent)s}
QMenu::item:disabled{color:%(disabled_text)s;background:transparent}
QMenu::separator{height:1px;background:%(border)s;margin:5px 8px}
QMenu::indicator{width:12px;height:12px;left:9px}
QMenu::indicator:checked{background:%(accent)s;border:2px solid %(accent)s;border-radius:3px;image:url("%(check)s")}
QMenu::indicator:unchecked{border:1px solid %(border)s;border-radius:3px}
QLineEdit,QComboBox,QAbstractSpinBox{background:%(field)s;border:%(bw)spx solid %(border)s;border-radius:%(r)spx;padding:%(input_pad)s;color:%(text)s;selection-background-color:%(accent)s;selection-color:%(on_accent)s}
QTextEdit,QTextBrowser{background:%(field)s;border:%(bw)spx solid %(border)s;border-radius:%(r)spx;color:%(text)s}
QLineEdit:focus,QComboBox:focus,QAbstractSpinBox:focus{border-color:%(accent)s}
QLineEdit:disabled,QComboBox:disabled{color:%(disabled_text)s}
QComboBox::drop-down{border:none;width:26px}
QComboBox::down-arrow{image:url("%(down)s");width:11px;height:11px}
QComboBox QAbstractItemView{background:%(surface)s;color:%(text)s;border:1px solid %(border)s;selection-background-color:%(accent)s;selection-color:%(on_accent)s;outline:0;padding:3px}
QAbstractSpinBox{padding-right:22px}
QAbstractSpinBox::up-button,QAbstractSpinBox::down-button{background:transparent;border:none;width:20px}
QAbstractSpinBox::up-arrow{image:url("%(up)s");width:9px;height:9px}
QAbstractSpinBox::down-arrow{image:url("%(down)s");width:9px;height:9px}
QCheckBox,QRadioButton{spacing:9px;padding:2px 0}
QCheckBox::indicator{width:15px;height:15px;background:%(field)s;border:%(bw)spx solid %(border)s;border-radius:3px}
QCheckBox::indicator:hover,QRadioButton::indicator:hover{border-color:%(accent)s}
QCheckBox::indicator:checked{background:%(accent)s;border-color:%(accent)s;image:url("%(check)s")}
QRadioButton::indicator{width:15px;height:15px;background:%(field)s;border:%(bw)spx solid %(border)s;border-radius:8px}
QRadioButton::indicator:checked{background:qradialgradient(cx:.5,cy:.5,radius:.5,fx:.5,fy:.5,stop:0 %(accent)s,stop:.55 %(accent)s,stop:.65 %(field)s,stop:1 %(field)s)}
QCheckBox:disabled,QRadioButton:disabled{color:%(disabled_text)s}
QSlider::groove:horizontal{height:5px;background:%(border)s;border-radius:2px}
QSlider::sub-page:horizontal{background:%(accent)s;border-radius:2px}
QSlider::handle:horizontal{width:15px;height:15px;margin:-5px 0;border-radius:7px;background:%(text)s}
QPushButton{background:%(button)s;border:%(bw)spx solid %(button_border)s;border-radius:%(r)spx;padding:%(btn_pad)s;color:%(text)s;font-weight:bold}
QPushButton:hover{background:%(hover)s}
QPushButton:pressed{background:%(pressed)s}
QPushButton:focus{border-color:%(accent)s}
QPushButton:disabled{color:%(disabled_text)s;background:%(disabled_bg)s}
QPushButton:default{background:%(preview_bg)s;border-color:%(preview_border)s;color:%(preview_fg)s}
QPushButton:default:hover{background:%(preview_hover)s}
QPushButton#btn_preview{background:%(preview_bg)s;border-color:%(preview_border)s;color:%(preview_fg)s}
QPushButton#btn_preview:hover{background:%(preview_hover)s}
QPushButton#btn_preview:disabled{background:%(disabled_bg)s;color:%(disabled_text)s;border-color:%(border)s}
QPushButton#btn_rename{background:%(rename_bg)s;border-color:%(rename_border)s;color:%(rename_fg)s}
QPushButton#btn_rename:hover{background:%(rename_hover)s}
QPushButton#btn_rename:disabled{background:%(rename_dis_bg)s;color:%(rename_dis_fg)s;border-color:%(rename_dis_border)s}
QPushButton#btn_remove{background:%(remove_bg)s;border-color:%(remove_border)s;color:%(remove_fg)s}
QPushButton#btn_remove:hover{background:%(remove_hover)s}
QPushButton#btn_remove:disabled{background:%(remove_dis_bg)s;color:%(remove_dis_fg)s;border-color:%(remove_dis_border)s}
QPushButton#btn_undo{background:%(undo_bg)s;border-color:%(undo_border)s;color:%(undo_fg)s}
QPushButton#btn_undo:hover{background:%(undo_hover)s}
QPushButton#btn_undo:disabled{background:%(undo_dis_bg)s;color:%(undo_dis_fg)s;border-color:%(undo_dis_border)s}
QGroupBox{background:%(group_bg)s;border:%(bw)spx solid %(border)s;border-radius:%(rc)spx;margin-top:26px;padding:12px 10px 10px 10px;font-family:'%(display)s';font-size:%(title_px)spx;font-weight:%(title_weight)s;color:%(title)s}
QGroupBox::title{subcontrol-origin:margin;left:2px;top:2px;padding:0 2px;background:transparent}
QStatusBar{background:%(bar)s;color:%(bar_text)s;border-top:%(bw)spx solid %(bar_border)s}
QStatusBar QLabel{color:%(bar_text)s}
QStatusBar::item{border:none}
QProgressBar{border:1px solid %(border)s;border-radius:4px;background:%(field)s;text-align:center;color:%(text)s;height:16px}
QProgressBar::chunk{background:%(accent)s;border-radius:3px}
QTableWidget{background:transparent;gridline-color:%(grid)s;border:1px solid %(grid)s;outline:0;selection-background-color:%(selected)s;selection-color:%(selected_text)s}
QTableWidget::item{padding:4px 8px}
QHeaderView{background:transparent;border:none}
QHeaderView::section{background:transparent;color:%(head)s;padding:6px 12px;border:none;border-bottom:%(bw)spx solid %(border)s;font-weight:bold}
QListWidget{background:%(list_bg)s;border:%(bw)spx solid %(border)s;border-radius:%(r)spx;outline:0}
QListWidget::item{padding:%(list_pad)s;color:%(text)s;border-radius:%(r)spx}
QListWidget::item:selected{background:%(selected)s;color:%(selected_text)s}
QListWidget::item:hover:!selected{background:%(soft)s}
QLabel#preview_label{background:%(label_bg)s;border:1px solid %(border)s;border-radius:%(r)spx;padding:8px}
QDialog QFrame#card{background:%(card_bg)s;border:%(bw)spx solid %(border)s;border-radius:%(rc)spx}
QScrollBar:vertical{background:transparent;width:12px;margin:2px}
QScrollBar:horizontal{background:transparent;height:12px;margin:2px}
QScrollBar::handle:vertical{background:%(scroll)s;border-radius:4px;min-height:30px}
QScrollBar::handle:horizontal{background:%(scroll)s;border-radius:4px;min-width:30px}
QScrollBar::handle:hover{background:%(accent)s}
QScrollBar::add-line,QScrollBar::sub-line{width:0;height:0;border:none;background:none}
QScrollBar::add-page,QScrollBar::sub-page{background:none}
QTabWidget::pane{border:%(bw)spx solid %(border)s}
QTabBar::tab{background:%(tab)s;color:%(tab_text)s;padding:8px 16px;border:%(bw)spx solid %(border)s;border-bottom:none}
QTabBar::tab:selected{background:%(accent)s;color:%(on_accent)s}
#modernRoot QFrame#topBar,#modernRoot QFrame#actionBar{background:transparent;border:none}
#modernRoot QFrame#card{background:%(card_bg)s;border:%(bw)spx solid %(card_border)s;border-radius:%(rc)spx}
#modernRoot QLabel#paneTitle{color:%(title)s;font-family:'%(display)s','Segoe UI';font-size:%(title_px)spx;font-weight:%(title_weight)s}
#modernRoot QLabel#paneCount{color:%(muted)s}
#modernRoot QLabel#muted,#modernRoot QLabel#summary{color:%(over_canvas)s}
#modernRoot QPushButton#flat{background:transparent;border:%(bw)spx solid transparent;color:%(muted)s;padding:4px 8px;font-weight:normal}
#modernRoot QPushButton#flat:hover{background:%(soft)s;color:%(text)s}
#modernRoot QPushButton#flat:disabled{color:%(disabled_text)s}
#modernRoot QFrame#topBar QPushButton#flat{color:%(over_canvas)s}
#modernRoot QPushButton#link{background:transparent;border:none;color:%(link)s;padding:0 4px;font-weight:bold;text-decoration:underline}
#modernRoot QPushButton#seg{background:%(seg_bg)s;padding:%(btn_pad)s;color:%(over_canvas)s;border-color:%(seg_border)s}
#modernRoot QPushButton#seg:hover{background:%(hover)s;color:%(text)s}
#modernRoot QPushButton#seg:checked{background:%(accent)s;color:%(on_accent)s;border-color:%(accent)s}
#modernRoot QFrame#dropZone{background:transparent;border:none}
#modernRoot QLabel#dropTitle{color:%(title)s;font-family:'%(display)s','Segoe UI';font-size:%(drop_px)spx;font-weight:%(title_weight)s}
#modernRoot QLabel#dropHint,#modernRoot QLabel#emptyHint{color:%(muted)s;font-size:14px}
#modernRoot QListWidget{border:none;background:transparent}
#modernRoot QListWidget::item{margin:1px 0}
#modernRoot QTableWidget{border:none;background:transparent;selection-background-color:transparent}
#modernRoot QHeaderView::section{font-size:12px}
#modernRoot QPushButton::menu-indicator{image:none;width:0}
#modernRoot QSplitter::handle{background:transparent}
#modernRoot QProgressBar#slimProgress{border:none;border-radius:0;background:transparent;height:4px;max-height:4px;min-height:4px}
#modernRoot QProgressBar#slimProgress::chunk{background:%(accent)s;border-radius:0}
QDialog#settingsModern QListWidget#settingsNav{background:%(bar)s;color:%(bar_text)s;border:none;border-right:%(bw)spx solid %(border)s;border-radius:0;padding:10px 8px}
QDialog#settingsModern QListWidget#settingsNav::item{padding:10px 14px;margin:1px 0;color:%(bar_text)s}
QDialog#settingsModern QListWidget#settingsNav::item:selected{background:%(accent)s;color:%(on_accent)s}
QDialog#settingsModern QListWidget#settingsNav::item:hover:!selected{background:%(nav_hover)s}
"""
