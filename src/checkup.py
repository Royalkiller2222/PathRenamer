"""The Check My Library window: missing episodes, videos that are there twice,
files that can't be recognized, videos without subtitles, and what airs next.

It only looks; library.py does the work in a background thread. The two things
that change something are asked for one by one: moving a copy to the Recycle
Bin, and putting files into the main window's list to rename them there."""
import csv
import logging
import threading
import time
from pathlib import Path

from PyQt6.QtCore import QFile, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication
from PyQt6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMenu, QMessageBox,
                             QProgressBar, QPushButton, QTabWidget, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator,
                             QVBoxLayout)

import library
from core import SUB_EXT, find_subtitle_siblings
from opensubs import parse_languages
from themes import THEMES
from ui import BackgroundJobs, WrapDelegate, show_in_folder

log = logging.getLogger("PathRenamer")

KINDS = {"tv": "TV Shows", "movie": "Movies", "anime": "Anime"}
CLOSED, OPEN = "▸  ", "▾  "
DATA = Qt.ItemDataRole.UserRole


class _Wrap(WrapDelegate):
    def room(self, index):
        depth, up = 0, index.parent()
        while up.isValid():
            depth, up = depth + 1, up.parent()
        return super().room(index) - (depth * self.parent().indentation() if index.column() == 0 else 0)


class Tree(QTreeWidget):
    """Rows that open and close with a click. The arrow is part of the text, so
    it looks right in every style."""

    def __init__(self, titles, widths, parent=None):
        super().__init__(parent)
        self.setHeaderLabels(titles)
        self.setRootIsDecorated(False)
        self.setIndentation(26)
        self.setWordWrap(True)
        self.setItemDelegate(_Wrap(self))
        self.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.setExpandsOnDoubleClick(False)
        self.setVerticalScrollMode(QTreeWidget.ScrollMode.ScrollPerPixel)
        header = self.header()
        header.setStretchLastSection(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for i, share in enumerate(widths):
            header.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
        self._shares = widths
        self.itemClicked.connect(self._clicked)
        self.itemExpanded.connect(lambda item: self._arrow(item, OPEN))
        self.itemCollapsed.connect(lambda item: self._arrow(item, CLOSED))

    def dress(self, c):
        self.setStyleSheet(
            f"QTreeWidget{{background:{c['list_bg']};border:1px solid {c['border']};border-radius:6px;outline:0}}"
            "QTreeWidget::item{padding:5px 6px} QTreeWidget::branch{image:none;background:transparent}"
            f"QTreeWidget::item:selected{{background:{c['selected']};color:{c['text']}}}"
            f"QTreeWidget::item:hover:!selected{{background:{c['soft']}}}")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for i, share in enumerate(self._shares):
            self.setColumnWidth(i, int(self.viewport().width() * share))
        self.scheduleDelayedItemsLayout()

    def _arrow(self, item, arrow):
        text = item.text(0)
        if text[:3] in (OPEN, CLOSED):
            item.setText(0, arrow + text[3:])

    def _clicked(self, item, _column):
        if item.childCount() and not QGuiApplication.keyboardModifiers() & (
                Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            item.setExpanded(not item.isExpanded())

    def add(self, texts, parent=None, data=None, bold=False, color=None, tip="", opens=False):
        item = QTreeWidgetItem([(CLOSED if opens else "") + texts[0], *texts[1:]])
        item.setData(0, DATA, data)
        for i in range(len(texts)):
            if bold:
                f = item.font(i)
                f.setBold(i == 0)
                item.setFont(i, f)
            if color:
                item.setForeground(i, QColor(color))
            if tip:
                item.setToolTip(i, tip)
        (self.addTopLevelItem if parent is None else parent.addChild)(item)
        return item


class CheckupWindow(QDialog):
    """Stays open next to the main window, and keeps its results when closed."""
    _found = pyqtSignal(object, object)          # which run it belongs to, a library.Found (None: the end)

    def __init__(self, cfg, parent=None, colors=None, engine=None, put_in_list=None, choose=None, save=None,
                 test_subtitles=None):
        """engine(): a new MatchEngine for a check-up. put_in_list(files, kind),
        choose(found, engine) -> (title, (database, number)) when the user says
        which show it is, test_subtitles(files) and save() (the settings) are
        the main window's."""
        super().__init__(parent)
        self.cfg, self.colors = cfg, colors or THEMES["dark"]
        self._engine = engine or (lambda: library.library_engine(self.cfg))
        self.put_in_list, self.choose, self.save = put_in_list, choose, save or (lambda: None)
        self.test_subtitles = test_subtitles
        self.check = None
        self.found = {}                          # key -> Found, in the order they were found
        self.extra = []                          # folders added here: [(kind, folder)]
        self._started = False
        self._looking = False                    # one show is looked up again
        self.jobs = BackgroundJobs(self)
        self.setWindowTitle("Check My Library")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        room = self.screen().availableSize()
        self.resize(min(1040, room.width() - 40), min(760, room.height() - 60))
        self._build()
        self._found.connect(self._arrived)
        self._clock = QTimer(self)
        self._clock.setInterval(200)
        self._clock.timeout.connect(self._show_progress)
        self._redraw = QTimer(self)              # not after every single show
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(300)
        self._redraw.timeout.connect(self._fill)
        self.show_folders()
        self._fill()

    # ── window ───────────────────────────────────────────────────────
    def _button(self, text, tip, slot, name=""):
        b = QPushButton(text)
        b.setObjectName(name)
        b.setToolTip(tip)
        b.setAutoDefault(False)
        b.clicked.connect(lambda: slot())
        return b

    def _build(self):
        L = QVBoxLayout(self)
        L.setSpacing(8)
        about = QLabel("Finds missing episodes, videos you have twice, and files PathRenamer can't recognize. "
                       "It only looks: nothing is renamed, moved or deleted.")
        about.setWordWrap(True)
        L.addWidget(about)
        self.folder_row = QVBoxLayout()
        self.folder_row.setSpacing(2)
        self.folder_boxes = []                   # [(QCheckBox, kind, folder)]
        L.addLayout(self.folder_row)
        row = QHBoxLayout()
        self.btn_folder = self._button("Add a Folder…", "Check another folder too, for example on a second drive",
                                       self._add_folder)
        row.addWidget(self.btn_folder)
        self.with_subtitles = QCheckBox("Also find videos without subtitles")
        self.with_subtitles.setToolTip("Looks into every video for subtitles inside it, which takes longer.\n"
                                       "The languages are the ones in Settings → Subtitles.")
        self.with_subtitles.setChecked(bool(self.cfg.get("checkup_subtitles")))
        row.addWidget(self.with_subtitles)
        row.addStretch()
        self.btn_check = self._button("Check Now", "", self._start_or_stop, "btn_preview")
        self.btn_check.setMinimumWidth(130)
        row.addWidget(self.btn_check)
        L.addLayout(row)
        self.status = QLabel()
        self.status.setWordWrap(True)
        L.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        keep = self.progress.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.progress.setSizePolicy(keep)
        self.progress.hide()
        L.addWidget(self.progress)

        self.tabs = QTabWidget()
        self.missing = Tree(["Show", "Missing", "You have"], (0.4, 0.42, 0.18))
        self.twice = Tree(["Episode or movie", "Quality", "Size"], (0.74, 0.14, 0.12))
        self.unknown = Tree(["File or folder", "Why"], (0.5, 0.5))
        self.silent = Tree(["Video", "Folder"], (0.5, 0.5))
        self.coming = Tree(["Airs", "Show", "Episode"], (0.17, 0.38, 0.45))
        self.pages = [(self.missing, "Missing Episodes"), (self.twice, "Twice"), (self.unknown, "Not Recognized"),
                      (self.silent, "No Subtitles"), (self.coming, "Coming Up")]
        for tree, name in self.pages:
            tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            tree.customContextMenuRequested.connect(lambda pos, t=tree: self._menu(t, pos))
            tree.itemSelectionChanged.connect(self._update_buttons)
            tree.dress(self.colors)
            self.tabs.addTab(tree, name)
        self.tabs.currentChanged.connect(lambda _: self._update_buttons())
        L.addWidget(self.tabs, 1)

        self.whole = QCheckBox("Also list whole seasons I don't have")
        self.whole.setChecked(bool(self.cfg.get("checkup_whole_seasons", True)))
        self.whole.toggled.connect(self._whole_toggled)
        self.btn_hidden = self._button("", "Hidden shows and seasons are left out of the list. Click to show them all "
                                       "again.", self._unhide)
        row = QHBoxLayout()
        row.addWidget(self.whole)
        row.addWidget(self.btn_hidden)
        row.addStretch()
        L.addLayout(row)
        row = QHBoxLayout()
        self.btn_copy = self._button("Copy List", "Copies this page as text", self._copy)
        self.btn_save = self._button("Save List…", "Saves this page as a text file or as a table for Excel", self._save)
        self.btn_folder_open = self._button("Show in Folder", "Opens the folder of the chosen row", self._show_folder)
        self.btn_bin = self._button("Move to Recycle Bin…", "Moves the chosen copies, with their subtitles, to the "
                                    "Recycle Bin", self._to_bin, "btn_remove")
        self.btn_choose = self._button("Which Show Is It?…", "Say which show the chosen folder is. PathRenamer "
                                       "remembers it.", self._choose)
        self.btn_list = self._button("Put in the List", "Adds the files to the list in the main window, to rename them "
                                     "or to download subtitles.\nThe chosen rows, or everything on this page.", self._put)
        self.btn_test = self._button("Test Their Subtitles…", "Checks the subtitles of every video of the chosen shows",
                                     self._test)
        close = self._button("Close", "", self.close)
        for b in (self.btn_copy, self.btn_save, self.btn_folder_open, None, self.btn_bin, self.btn_choose,
                  self.btn_list, self.btn_test, close):
            row.addStretch() if b is None else row.addWidget(b)
        L.addLayout(row)

    def refresh(self, cfg, colors):
        """The settings or the look of the main window changed."""
        self.cfg, self.colors = cfg, colors
        for tree, _ in self.pages:
            tree.dress(colors)
        if not self.running():
            self.show_folders()
        self._fill()

    def show_folders(self):
        """The library folders of the settings and the added ones, each with a check box."""
        off = {str(f) for box, _, f in self.folder_boxes if not box.isChecked()}
        while self.folder_row.count():
            w = self.folder_row.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.folder_boxes = []
        for kind, folder in library.folders_from_config(self.cfg) + self.extra:
            text = str(folder)
            box = QCheckBox(f"{KINDS[kind]}:  " + (text if len(text) <= 90 else f"{text[:30]}…{text[-58:]}"))
            box.setToolTip(text)
            box.setChecked(str(folder) not in off)
            box.toggled.connect(lambda _: self._update_buttons())
            self.folder_boxes.append((box, kind, folder))
            self.folder_row.addWidget(box)
        if not self.folder_boxes and self.check is None:
            self.status.setText("No library folder is set yet. Set one under Settings → Folders, or add a folder here.")
        self._update_buttons()

    def _add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose a Library Folder")
        if not folder:
            return
        ask = QMessageBox(self)
        ask.setWindowTitle("Check My Library")
        ask.setText(f"What is in {folder}?")
        buttons = {ask.addButton(name, QMessageBox.ButtonRole.AcceptRole): kind for kind, name in KINDS.items()}
        ask.addButton(QMessageBox.StandardButton.Cancel)
        ask.exec()
        kind = buttons.get(ask.clickedButton())
        if kind:
            self.extra.append((kind, folder))
            self.show_folders()

    # ── the check-up ─────────────────────────────────────────────────
    def running(self):
        return self._clock.isActive() or self._looking

    def _start_or_stop(self):
        if self._clock.isActive():
            self.check.stop()
            self._ended("Stopped. ")
        else:
            self.start()

    def start(self):
        folders = [(kind, folder) for box, kind, folder in self.folder_boxes if box.isChecked()]
        if not folders:
            return
        self.cfg["checkup_subtitles"] = self.with_subtitles.isChecked()
        self.save()
        languages = parse_languages(self.cfg.get("subs_languages", "")) if self.with_subtitles.isChecked() else ()
        self.found.clear()
        self._started = True
        check = self.check = library.LibraryCheck(None, folders, languages)

        def work():
            try:
                check.use(self._engine())        # (opens files and databases: not in the window's thread)
                for found in check.run():
                    self._found.emit(check, found)
                    if check.stopped:
                        return
            except Exception as e:
                log.exception("The library check stopped")
                check.problem = str(e) or type(e).__name__
            try:
                self._found.emit(check, None)
            except RuntimeError:                 # PathRenamer was closed meanwhile
                pass
        threading.Thread(target=work, daemon=True).start()
        self._clock.start()
        self._show_progress()
        self._fill()

    def _arrived(self, check, found):
        if check is not self.check or check.stopped:
            return
        if found is None:
            self._ended()
            return
        self._keep(found)
        if not self._redraw.isActive():
            self._redraw.start()

    def _keep(self, found):
        """A show found again in another folder takes the place of the first one."""
        self.found[found.key or (found.kind, str(found.files[0] if found.files else found.folder),
                                 bool(found.twice))] = found

    def _show_progress(self):
        c = self.check
        self.progress.setVisible(True)
        self.progress.setRange(0, c.total)
        self.progress.setValue(c.done)
        self.status.setText(f"{c.now}   ({c.done} of {c.total})" if c.total else c.now or "Starting…")
        self._update_buttons()

    def _ended(self, first=""):
        self._clock.stop()
        self.progress.hide()
        c = self.check
        looked = [f"{n} {what}{'s' if n != 1 else ''}" for n, what in ((c.shows, "show"), (c.movies, "movie")) if n]
        text = first + (f"Checked {' and '.join(looked)}." if looked else "No videos were found in these folders.")
        if c.unreachable:
            text += "  Not there: " + ", ".join(map(str, c.unreachable)) + "."
        if c.problem:
            text += f"  It stopped early: {c.problem}"
        self.status.setText(text)
        self._fill()

    # ── the pages ────────────────────────────────────────────────────
    def _hidden(self):
        return set(self.cfg.get("checkup_hidden") or [])

    @staticmethod
    def _row(item):
        """Names a row, to find it again after the page was filled anew."""
        what, names = (item.data(0, DATA) or (None, None))[1], []
        while item is not None:
            names.append(item.text(0).removeprefix(OPEN).removeprefix(CLOSED))
            item = item.parent()
        return (*names, str(what) if isinstance(what, Path) else "")

    def _fill(self):
        """Everything found so far, by name; what was open or chosen stays so."""
        self._redraw.stop()
        began = time.monotonic()
        everything = sorted(self.found.values(), key=lambda f: f.title.lower())
        for tree, _ in self.pages:
            opened = {tree.topLevelItem(i).text(0)[3:] for i in range(tree.topLevelItemCount())
                      if tree.topLevelItem(i).isExpanded()}
            at, chosen = tree.verticalScrollBar().value(), {self._row(i) for i in tree.selectedItems()}
            tree.setUpdatesEnabled(False)
            tree.clear()
            {self.missing: self._fill_missing, self.twice: self._fill_twice, self.unknown: self._fill_unknown,
             self.silent: self._fill_silent, self.coming: self._fill_coming}[tree](everything)
            for i in range(tree.topLevelItemCount()):
                item = tree.topLevelItem(i)
                if item.childCount() and item.text(0)[3:] in opened:
                    item.setExpanded(True)
            rows = QTreeWidgetItemIterator(tree) if chosen else None
            while rows is not None and rows.value() is not None:
                if self._row(rows.value()) in chosen:
                    rows.value().setSelected(True)
                rows += 1
            tree.setUpdatesEnabled(True)
            tree.verticalScrollBar().setValue(at)
        self._name_pages(everything)
        self._update_buttons()
        self._redraw.setInterval(max(300, int((time.monotonic() - began) * 10000)))      # a huge library: less often

    def _name_pages(self, everything):
        hidden, whole = self._hidden(), self.whole.isChecked()
        counts = [sum(len(s.missing) for f in everything for s in f.without(hidden, whole)),
                  sum(len(f.twice) for f in everything), sum(len(f.unknown) for f in everything),
                  sum(len(f.silent) for f in everything), sum(1 for f in everything if f.upcoming)]
        for i, ((_, name), n) in enumerate(zip(self.pages, counts)):
            self.tabs.setTabText(i, f"{name} ({n})" if n else name)
        self.tabs.setTabVisible(3, bool(counts[3]) or (self.check is not None and bool(self.check.languages)))
        self.btn_hidden.setText(f"{len(hidden)} Hidden: Show Again")
        self.btn_hidden.setVisible(bool(hidden))

    def _nothing(self, tree, text):
        """A page without rows says why."""
        if not tree.topLevelItemCount():
            waiting = "Still looking…" if self.running() else "Click Check Now to begin." if not self._started else text
            item = tree.add([waiting], color=self.colors["muted"])
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            item.setFirstColumnSpanned(True)

    def _fill_missing(self, everything):
        tree, hidden, whole = self.missing, self._hidden(), self.whole.isChecked()
        for f in everything:
            seasons = f.without(hidden, whole)
            if not seasons:
                continue
            gaps = sum(len(s.missing) for s in seasons if not s.whole or f.absolute)
            gone = sum(1 for s in seasons if s.whole and not f.absolute)
            what = " and ".join(filter(None, (
                f"{gaps} episode{'s' if gaps > 1 else ''}" if gaps else "",
                f"{gone} whole season{'s' if gone > 1 else ''}" if gone else "")))
            show = tree.add([f.title, what, f"{f.there} of {f.total}"], data=(f, None), bold=True, opens=True)
            for s in seasons:
                name = "Episodes" if f.absolute else f"Season {s.number}"
                titles = not s.whole and len(s.missing) <= 100
                row = tree.add([name, "All of it" if s.whole else s.numbers(), f"{s.total - len(s.missing)} of {s.total}"],
                               show, (f, s), opens=titles)
                if titles:
                    for e in s.missing:
                        tree.add([f"{e['number']}.  {e['title']}", f"Aired {library.day_text(e['date'])}"], row, (f, s),
                                 color=self.colors["muted"])
                    row.setExpanded(True)
        self._nothing(tree, "Nothing is missing.")

    def _fill_twice(self, everything):
        for f in everything:
            for c in f.twice:
                row = self.twice.add([c.name, f"{len(c.files)} files", ""], data=(f, None), bold=True, opens=True)
                lines = [self.check.quality(path)[0] for path in c.files]
                for i, path in enumerate(c.files):
                    best = i == 0 and lines[0] > lines[1] and 0 not in lines
                    self.twice.add([f"{path.name}\nin {path.parent}", (f"{lines[i]}p" if lines[i] else "")
                                    + ("\nThe best one" if best else ""), library.size_text(path)], row, (f, path),
                                   tip=str(path), color=self.colors["row_ok_fg"] if best else None)
                row.setExpanded(True)
        self._nothing(self.twice, "Nothing is there twice.")

    def _fill_unknown(self, everything):
        for f in everything:
            for path, why in f.unknown:
                self.unknown.add([path.name, why], data=(f, path), tip=str(path))
        self._nothing(self.unknown, "Everything was recognized.")

    def _fill_silent(self, everything):
        for f in everything:
            if len(f.silent) == 1:
                self.silent.add([f.silent[0].name, str(f.silent[0].parent)], data=(f, f.silent[0]))
            elif f.silent:
                row = self.silent.add([f.title, f"{len(f.silent)} videos"], data=(f, None), bold=True, opens=True)
                for path in f.silent:
                    self.silent.add([path.name, str(path.parent)], row, (f, path))
        self._nothing(self.silent, "Every video has subtitles.")

    def _fill_coming(self, everything):
        for f in sorted((f for f in everything if f.upcoming), key=lambda f: f.upcoming["date"]):
            e = f.upcoming
            self.coming.add([library.day_text(e["date"]), f.title,
                             f"{f.tag(e['season'], e['number'])}  {e.get('title') or ''}".strip()], data=(f, None))
        self._nothing(self.coming, "None of these shows has a date for its next episode.")

    # ── what can be done ─────────────────────────────────────────────
    def _rows(self, tree=None):
        """[(Found, Season or Path or None)] of the chosen rows."""
        tree = tree or self.tabs.currentWidget()
        return [d for d in (i.data(0, DATA) for i in tree.selectedItems()) if d]

    def _files(self):
        """The files of the chosen rows (all of the page when nothing is chosen)."""
        tree, out = self.tabs.currentWidget(), []
        rows = self._rows() or [d for d in (tree.topLevelItem(i).data(0, DATA)
                                            for i in range(tree.topLevelItemCount())) if d]
        for f, what in rows:
            if tree is self.unknown:
                files = f.files if what is None or what.is_dir() or what == f.folder else [what]
            elif tree is self.silent:
                files = [what] if what else f.silent
            else:
                files = f.files
            out += [(f.kind, p) for p in files]
        return list(dict.fromkeys(out))

    def _update_buttons(self):
        tree, rows, done = self.tabs.currentWidget(), self._rows(), not self.running()
        some = any(tree.topLevelItem(i).data(0, DATA) for i in range(tree.topLevelItemCount()))
        self.btn_check.setText("Stop" if self._clock.isActive() else "Check Now")
        self.btn_check.setEnabled(self._clock.isActive() or (done and any(box.isChecked()
                                                                          for box, _, _ in self.folder_boxes)))
        for w in (self.with_subtitles, self.btn_folder, *(box for box, _, _ in self.folder_boxes)):
            w.setEnabled(done)
        self.btn_copy.setEnabled(some)
        self.btn_save.setEnabled(some)
        self.btn_folder_open.setEnabled(len(rows) == 1)
        self.whole.setVisible(tree is self.missing)
        for b, shown, ok in ((self.btn_bin, tree is self.twice, done and any(isinstance(w, Path) for _, w in rows)),
                             (self.btn_choose, tree is self.unknown and self.choose is not None,
                              done and len(rows) == 1 and rows[0][0].kind != "movie" and rows[0][0].id is None),
                             (self.btn_list, tree in (self.unknown, self.silent) and self.put_in_list is not None, some),
                             (self.btn_test, tree in (self.missing, self.coming) and self.test_subtitles is not None,
                              bool(rows))):
            b.setVisible(shown)
            b.setEnabled(ok)

    def _menu(self, tree, pos):
        item = tree.itemAt(pos)
        data = item.data(0, DATA) if item else None
        if not data:
            return
        found, what = data
        menu = QMenu(self)
        if tree is self.missing and found.key:
            menu.addAction("Hide This Show").triggered.connect(lambda: self._hide(found.key))
            if isinstance(what, library.Season) and not found.absolute:
                menu.addAction(f"Hide Season {what.number}").triggered.connect(
                    lambda: self._hide(f"{found.key}:{what.number}"))
        menu.addAction("Show in Folder").triggered.connect(self._show_folder)
        menu.exec(tree.viewport().mapToGlobal(pos))

    def _hide(self, key):
        self.cfg["checkup_hidden"] = sorted(self._hidden() | {key})
        self.save()
        self._fill()

    def _unhide(self):
        self.cfg["checkup_hidden"] = []
        self.save()
        self._fill()

    def _whole_toggled(self, on):
        self.cfg["checkup_whole_seasons"] = on
        self.save()
        self._fill()

    def _show_folder(self):
        rows = self._rows()
        if rows:
            found, what = rows[0]
            show_in_folder(what if isinstance(what, Path) else found.folder or found.files[0])

    def _put(self):
        by_kind = {}
        for kind, path in self._files():
            by_kind.setdefault(kind, []).append(path)
        if by_kind:                              # (the list is for one kind at a time: the one with the most files)
            kind = max(by_kind, key=lambda k: len(by_kind[k]))
            self.put_in_list(by_kind[kind], kind)

    def _test(self):
        self.test_subtitles([p for _, p in self._files()])

    def _choose(self):
        """The user says which show a folder is; then its episodes are looked at."""
        found, check = self._rows()[0][0], self.check        # (an unknown show: only one row can be chosen)
        chosen = self.choose(found, check.engine)
        if chosen:
            self._look_again([(found, chosen)])

    def _look_again(self, shows):
        """[(Found, (title, (database, number)))]: what is missing there now?"""
        check, names = self.check, ", ".join(f.name for f, _ in shows)

        def done(again, error):
            self._looking = False
            for old, new in again or []:
                self.found = {k: f for k, f in self.found.items() if f is not old}
                for f in new:
                    self._keep(f)
            self._ended()
            if error is not None:
                self.status.setText(f"{names} couldn't be looked up: {error}")
        self._looking = True
        self.status.setText(f"Looking up {names}…")
        self._update_buttons()
        self.jobs.run(lambda: [(f, check.again(f, title)) for f, title in shows], done)

    def _to_bin(self):
        """Only the copies the user chose, and only into the Recycle Bin."""
        chosen = {}                              # file -> its show or movie; the parts of a video go together
        for found, path in self._rows():
            if isinstance(path, Path):
                chosen.update(dict.fromkeys(library.parts_of(path, found.files), found))
        involved = list({id(f): f for f in chosen.values()}.values())
        lost = [name for f in involved for name in f.lost_without(chosen)]
        warning = "" if not lost else ("\n\nAfter this you no longer have " + ", ".join(lost[:5])
                                       + (f" and {len(lost) - 5} more" if len(lost) > 5 else "") + ".")
        names = "\n".join(p.name for p in list(chosen)[:12]) + ("\n…" if len(chosen) > 12 else "")
        B = QMessageBox.StandardButton
        if QMessageBox.question(self, "Move to Recycle Bin",
                                f"Move {len(chosen)} file{'s' if len(chosen) > 1 else ''} to the Recycle Bin?\n\n{names}"
                                + warning, B.Yes | B.No, B.No) != B.Yes:
            return
        failed, there = [], {id(f): sum(map(bool, f.placed.values())) for f in involved}
        for path, found in chosen.items():
            shared = any(p != path and p.parent == path.parent and p.stem.lower() == path.stem.lower()
                         for p in found.files)       # "Movie.mp4" goes, "Movie.mkv" still needs "Movie.eng.srt"
            subtitles = [] if shared else [s for s in find_subtitle_siblings(path) if s.suffix.lower() in SUB_EXT
                                           and s.stem.lower().startswith(path.stem.lower())]
            if not self._bin(path):
                failed.append(path.name)
                continue
            for s in subtitles:
                self._bin(s)
            for f in self.found.values():        # (a movie can be on several pages)
                f.forget(path)
        self.found = {k: f for k, f in self.found.items() if f.id or f.twice or f.unknown or f.silent}
        self._fill()
        emptier = [f for f in involved if f.id and sum(map(bool, f.placed.values())) < there[id(f)]]
        if emptier:                              # an episode without any file left is missing now
            self._look_again([(f, (f.name, f.id)) for f in emptier])
        if failed:
            QMessageBox.warning(self, "Move to Recycle Bin",
                                "These files could not be moved to the Recycle Bin, so they were left alone (network "
                                "drives have none):\n\n" + "\n".join(failed[:10]))

    @staticmethod
    def _bin(path):
        done = QFile.moveToTrash(str(path))
        log.info(f"Moved to the Recycle Bin: {path}" if (done[0] if isinstance(done, tuple) else done)
                 else f"Couldn't be moved to the Recycle Bin: {path}")
        return done[0] if isinstance(done, tuple) else done

    # ── the lists as text ────────────────────────────────────────────
    def table(self):
        """The page on screen: (column names, rows)."""
        tree, hidden, whole = self.tabs.currentWidget(), self._hidden(), self.whole.isChecked()
        everything = sorted(self.found.values(), key=lambda f: f.title.lower())
        if tree is self.missing:
            return ("Show", "Season", "Episode", "Title", "Aired"), [
                (f.title, "" if f.absolute else s.number, e["number"], e["title"], e["date"])
                for f in everything for s in f.without(hidden, whole) for e in s.missing]
        if tree is self.twice:
            return ("Episode or movie", "File", "Quality", "Size"), [
                (c.name, str(p), f"{self.check.quality(p)[0] or ''}", library.size_text(p))
                for f in everything for c in f.twice for p in c.files]
        if tree is self.unknown:
            return ("File or folder", "Why"), [(str(p), why) for f in everything for p, why in f.unknown]
        if tree is self.silent:
            return ("Video",), [(str(p),) for f in everything for p in f.silent]
        return ("Airs", "Show", "Season", "Episode", "Title"), [
            (f.upcoming["date"], f.title, "" if f.absolute else f.upcoming["season"], f.upcoming["number"],
             f.upcoming.get("title") or "")
            for f in sorted((f for f in everything if f.upcoming), key=lambda f: f.upcoming["date"])]

    def text(self):
        if self.tabs.currentWidget() is self.missing:
            out = []
            for f in sorted(self.found.values(), key=lambda f: f.title.lower()):
                lines = library.missing_lines(f, self._hidden(), self.whole.isChecked())
                if lines:
                    out += [f.title, *("  " + line for line in lines), ""]
            return "\n".join(out).rstrip() + "\n"
        return "\n".join("  ".join(str(x) for x in row if x != "") for row in self.table()[1]) + "\n"

    def _copy(self):
        QGuiApplication.clipboard().setText(self.text())
        self.status.setText("Copied.")

    def _save(self):
        name = self.tabs.tabText(self.tabs.currentIndex()).split(" (")[0]
        path, _ = QFileDialog.getSaveFileName(self, "Save List", f"{name}.txt",
                                              "Text (*.txt);;Table for Excel (*.csv)")
        if not path:
            return
        try:
            if path.lower().endswith(".csv"):
                with open(path, "w", encoding="utf-8-sig", newline="") as f:
                    names, rows = self.table()
                    csv.writer(f).writerows([names, *rows])
            else:
                Path(path).write_text(self.text(), "utf-8")
            self.status.setText(f"Saved to {path}")
        except OSError as e:
            QMessageBox.warning(self, "Save List", f"The list could not be saved:\n{e}")

    def quit(self):
        """PathRenamer closes: stop looking."""
        if self.check is not None:
            self.check.stop()
        self._clock.stop()
