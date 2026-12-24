"""The styles of the window (src/looks): each one is complete, readable, and can
be switched on and off without touching the user's list, preview or settings."""
import re
from pathlib import Path

import pytest

from conftest import run_preview, wait_until

pytest.importorskip("PyQt6.QtWidgets")

import core  # noqa: E402
import themes  # noqa: E402

KEYS = ["marquee", "departures", "ink", "mixtape", "dusk"]
SRC = Path(core.__file__).parent


@pytest.fixture
def looks(main, qapp):
    import looks
    return looks


@pytest.fixture(params=KEYS)
def look(request, looks):
    return looks.look_for({"style": request.param})


def _light(color):
    def part(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * part(color.redF()) + 0.7152 * part(color.greenF()) + 0.0722 * part(color.blueF())


def contrast(a, b):
    from PyQt6.QtGui import QColor
    hi, lo = sorted((_light(QColor(a)), _light(QColor(b))), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_the_settings_offer_every_style(looks):
    assert [key for key, _, _ in looks.STYLES] == ["classic"] + KEYS
    assert all(name and note for _, name, note in looks.STYLES)
    assert core.DEFAULTS["style"] == "classic"
    assert looks.look_for({}) is None and looks.look_for({"style": "a style that was removed"}) is None


def test_a_style_is_complete(look):
    from PyQt6.QtGui import QColor
    assert set(look.colors) == set(themes.ROLE_KEYS)
    assert all(QColor(c).isValid() for c in look.colors.values())
    for density in ("comfortable", "compact"):
        sheet = look.stylesheet(density)
        assert "%(" not in sheet and sheet.count("{") == sheet.count("}")
        for picture in re.findall(r"url\(([^)]+)\)", sheet):
            assert Path(picture.strip("\"'")).is_file()


def test_a_style_brings_its_fonts(look):
    """The exact fonts, not a replacement by the computer, each with its licence."""
    from PyQt6.QtGui import QFont, QFontInfo
    for family in (look.body, look.display, look.mono):
        assert QFontInfo(QFont(family)).family() == family
    folder = SRC / "looks" / "fonts"
    for name in look.files:
        assert (folder / name).is_file()
        assert "SIL OPEN FONT LICENSE" in (folder / f"{name.split('-')[0]}-LICENSE.txt").read_text("utf-8").upper()


def test_no_font_file_is_left_over(looks):
    used = {name for look in looks.LOOKS.values() for name in look.files}
    assert {f.name for f in (SRC / "looks" / "fonts").glob("*.ttf")} == used


def test_dialogs_are_readable(look):
    from PyQt6.QtWidgets import QDialog
    d = QDialog()
    d.setStyleSheet(look.stylesheet())
    d.resize(60, 60)
    c = dict(look.colors, dialog=d.grab().toImage().pixelColor(30, 30))
    for text, back in (("text", "dialog"), ("text", "surface"), ("muted", "dialog"), ("muted", "surface"),
                       ("preview_fg", "preview_bg"), ("rename_fg", "rename_bg")):
        assert contrast(c[text], c[back]) >= 4.5, (text, back)


@pytest.mark.parametrize("key", KEYS)
def test_rows_are_readable(looks, qapp, make_window, key):
    """Every text of the preview against the row as it is really drawn, at the
    top and the bottom of the list."""
    from PyQt6.QtCore import QPoint, QRect, QRectF
    from PyQt6.QtGui import QPainter
    w = make_window(style=key, animations=False)
    w.resize(1300, 860)
    w.show()
    w.preview_empty.setText("")
    qapp.processEvents()
    pane = w._preview_stack
    empty = w.grab(QRect(pane.mapTo(w, QPoint(0, 0)), pane.size())).toImage()
    look, faint = w.table.look, []
    for top in (40, empty.height() - 70):
        for kind in ("ok", "low", "conflict", "error"):
            for selected in (False, True):
                picture = empty.copy()
                p = QPainter(picture)
                looks.smooth(p)
                look.row(p, QRectF(0, top, picture.width(), 60), int(picture.width() * .88), kind, selected, 1)
                p.end()
                backs = sorted((picture.pixelColor(x, y) for x in range(24, int(picture.width() * .84), 12)
                                for y in range(top + 10, top + 50, 4)), key=_light)
                backs = backs[len(backs) // 20], backs[-1 - len(backs) // 20]
                for role in ("source", "match", "reason", "folder", "name", "subs"):
                    ratio = min(contrast(look.ink(role, kind, selected), b) for b in backs)
                    if ratio < 4.5:
                        faint.append((role, kind, selected, top, round(ratio, 2)))
    assert not faint


def test_switching_keeps_everything(main, qapp, make_window, tmp_path):
    """Through every style and back: the same list, preview, texts and colours."""
    folder = tmp_path / "in"
    folder.mkdir()
    files = [folder / "Heat.1995.1080p.mkv", folder / "Alien.1979.720p.mkv"]
    for f in files:
        f.write_bytes(b"x")
    w = make_window(animations=False)
    w.resize(1300, 860)
    w.show()
    run_preview(main, w, files)

    def state():
        t = w.table
        return ([[t.item(r, c).text() if t.item(r, c) else "" for c in range(t.columnCount())] for r in range(t.rowCount())],
                w.file_list.count(), w.btn_preview.text(), w.btn_rename.text(), w.btn_undo.text(), w.btn_remove.text(),
                w.summary.text(), w.styleSheet(), w.btn_rename.isEnabled())
    w.table.selectRow([row[0] for row in state()[0]].index(files[1].name))
    qapp.processEvents()
    before = state()
    assert len(before[0]) == 2 and w.banner.isHidden()
    for key in KEYS:
        w._set_style(key)
        qapp.processEvents()
        assert w.table.rowCount() == 2 and w.file_list.count() == 2
        assert not w.banner.isHidden() and w.act_style[key].isChecked()
        assert not any(a.isChecked() for a in w.act_theme.values())
        assert make_window.saved["style"] == key
        assert "Alien.1979" in w.details.body.text()          # of the selected row
        assert not w.grab().isNull()
    w._set_style("classic")
    qapp.processEvents()
    assert state() == before and w.banner.isHidden()
    assert w.act_theme["dark"].isChecked()


def test_the_themes_are_inside_classic(main, qapp, make_window, monkeypatch):
    w = make_window(style="marquee", animations=False)
    w.show()
    w.activateWindow()
    qapp.processEvents()
    bar = {a.text(): a.menu() for a in w.menuBar().actions()}
    styles = {a.text(): a for a in bar["Styles"].actions()}
    assert list(styles) == ["Classic", "Marquee", "Departures", "Ink", "Mixtape", "Dusk"]
    assert [a.text() for a in styles["Classic"].menu().actions() if not a.isSeparator()] == [
        "Dark", "Emerald", "Midnight", "Light", "Custom", "Edit Custom Theme…"]
    assert all(a.menu() is None for name, a in styles.items() if name != "Classic")
    assert [name for name, a in styles.items() if a.isChecked()] == ["Marquee"]

    w.act_theme["light"].trigger()               # a theme brings Classic with it
    assert (w.cfg["style"], w.cfg["theme"]) == ("classic", "light") and w.banner.isHidden()
    assert [name for name, a in styles.items() if a.isChecked()] == ["Classic"]
    assert w.act_theme["light"].isChecked() and "#0b100b" not in w.styleSheet()

    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    for number, key in enumerate(["classic"] + KEYS, 1):
        QTest.keyClick(w, Qt.Key(ord(str(number))), Qt.KeyboardModifier.ControlModifier)
        assert w.cfg["style"] == key and w.act_style[key].isChecked()
    QTest.keyClick(w, Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(w, Qt.Key.Key_F12)            # or Qt thinks Ctrl is still down, also in the next test
    assert (w.cfg["style"], w.cfg["theme"]) == ("classic", "light")          # the theme from before

    # making a custom theme shows Classic; Cancel goes back to the style from before
    w._set_style("ink")
    seen = []
    monkeypatch.setattr(main.CustomThemeDialog, "exec", lambda self: seen.append(w.cfg["style"]) or False)
    w.act_theme["custom"].trigger()
    assert seen == ["classic"] and w.act_style["ink"].isChecked() and not w.banner.isHidden()
    assert not any(a.isChecked() for a in w.act_theme.values()) and w.cfg["theme"] == "light"


@pytest.mark.parametrize("key", KEYS)
def test_layouts_and_low_windows(main, qapp, make_window, key):
    w = make_window(style=key, animations=False)
    w.resize(1300, 860)
    w.show()
    qapp.processEvents()
    assert not w.banner.isHidden() and not w.details.isHidden()
    w.resize(760, 600)                        # panes on top of each other, and low
    assert w.banner.isHidden() and w.details.isHidden()
    w.resize(1300, 860)
    assert not w.banner.isHidden() and not w.details.isHidden()
    assert w.cfg["show_details"] is True
    w._set_layout("classic")
    qapp.processEvents()
    assert w.btn_preview.text().strip() == "Preview Renames"
    w._set_layout("modern")
    assert not w.banner.isHidden() and w.btn_preview.text().strip() == "Preview"


def test_details_are_right_when_the_window_grows(main, qapp, make_window, tmp_path):
    files = [tmp_path / "Heat.1995.mkv", tmp_path / "Alien.1979.mkv"]
    for f in files:
        f.write_bytes(b"x")
    w = make_window(style="ink", animations=False)
    w.resize(760, 600)
    w.show()
    run_preview(main, w, files)
    qapp.processEvents()
    assert w.details.isHidden()
    w.table.selectRow(1)
    w.resize(1300, 860)
    qapp.processEvents()
    assert not w.details.isHidden() and w.table.get_cands()[1].source.name in w.details.body.text()


def test_choosing_a_style_in_the_settings(main, qapp, make_window):
    w = make_window(theme="custom", custom_theme={"name": "Mine", "base": "dark", "colors": {"accent": "#ff0000"}})
    mine = dict(w.cfg["custom_theme"])
    d = main.SettingsDialog(w.cfg, w, page="Appearance")
    assert d.style_combo.currentData() == "classic" and not d.theme_combo.isHidden()
    d.style_combo.setCurrentIndex(d.style_combo.findData("dusk"))
    assert d.theme_combo.isHidden()                 # themes are only for Classic
    d._save()
    assert d.cfg["style"] == "dusk"
    assert (d.cfg["theme"], d.cfg["custom_theme"]) == ("custom", mine)       # kept for later


@pytest.mark.parametrize("key", KEYS)
def test_rows_appear_one_after_another_and_stay(main, qapp, make_window, tmp_path, key):
    files = [tmp_path / f"Film {n}.2001.mkv" for n in range(3)]
    for f in files:
        f.write_bytes(b"x")
    w = make_window(style=key, animations=True)
    w.resize(1300, 860)
    w.show()
    run_preview(main, w, files)
    assert wait_until(qapp, lambda: all(w.table.age(r) >= 1 for r in range(3)))
    assert wait_until(qapp, lambda: not w.table._arriving.isActive())


def test_long_names_break_in_good_places(main, qapp):
    from looks import kit
    key = ("DejaVu Sans", 13, False, 0.0)
    f = kit.font(*key)
    lines = kit._broken("severance.s01e01.2160p.web.h265-ggez.mkv", f, 150).split("\u2028")
    assert len(lines) > 1 and "".join(lines) == "severance.s01e01.2160p.web.h265-ggez.mkv"
    assert all(line[-1] in "._-" for line in lines[:-1]) and lines[-1] != "mkv"
    folder = kit._broken("/Media/TV Shows/Breaking Bad (2008)/Season 02/", f, 200).split("\u2028")
    assert all(line.endswith("/") for line in folder)
    assert kit._broken("Short.mkv", f, 400) == "Short.mkv"


def test_the_command_line_never_needs_the_styles():
    """Docker has no window, no fonts and no Qt."""
    for name in ("cli.py", "core.py", "docker_start.py"):
        path = SRC / name
        if path.is_file():
            assert not re.search(r"^\s*(import|from) looks", path.read_text("utf-8"), re.M)
