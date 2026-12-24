"""The styles of the window (Settings → Appearance → Style).

"Original" is the plain look with the colour themes of themes.py. Every other
style brings its own colours, fonts, header, rows and buttons: one file each in
this folder. To remove a style, delete its file and its line below (and its
fonts in looks/fonts)."""
import themes
from looks.base import smooth  # noqa: F401
from looks.departures import Departures
from looks.dusk import Dusk
from looks.ink import Ink
from looks.marquee import Marquee
from looks.mixtape import Mixtape

LOOKS = {look.key: look for look in (Marquee(), Departures(), Ink(), Mixtape(), Dusk())}
STYLES = [("original", "Original", "The plain look, with your choice of color theme.")] + \
         [(look.key, look.name, look.note) for look in LOOKS.values()]


def look_for(cfg):
    """The style chosen in the settings; None is the Original look."""
    look = LOOKS.get(cfg.get("style"))
    if look is not None:
        look.load()
    return look


def palette_for(cfg):
    look = look_for(cfg)
    return dict(look.colors) if look is not None else themes.palette_for(cfg)


def window_stylesheet(cfg):
    look, density = look_for(cfg), cfg.get("density", "comfortable")
    return look.stylesheet(density) if look is not None else themes.app_stylesheet(themes.palette_for(cfg), density)


def dialog_stylesheet(cfg):
    """For dialogs with tabs that style themselves."""
    look, pal = look_for(cfg), themes.palette_for(cfg)
    return look.stylesheet() if look is not None else themes.base_stylesheet(pal) + themes.tab_stylesheet(pal)


def tab_stylesheet(cfg):
    return "" if look_for(cfg) is not None else themes.tab_stylesheet(themes.palette_for(cfg))
