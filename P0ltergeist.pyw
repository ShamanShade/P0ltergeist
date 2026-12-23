"""P0ltergeist: everything installed on this PC on one full-screen page, with TinyRec macros and Ember built in."""
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path

from PyQt6.QtCore import QFileInfo, QRect, QSettings, QEvent, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QKeyEvent, QLinearGradient, QPainter, QPainterPath, QPixmap, QShortcut
from PyQt6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFileIconProvider,
                             QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                             QMessageBox, QPushButton, QScrollArea, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

import ember
import games
import library
import updater
import windows
from controller import Controller
from keyboard import Keyboard

HERE = Path(__file__).resolve().parent
FROZEN = getattr(sys, "frozen", False)              # installed with P0ltergeist-Setup.exe
CONFIG = Path(os.environ.get("APPDATA") or Path.home()) / "P0ltergeist" / "config.json"
DEFAULTS = {"pins": [], "folders": [], "custom": [], "experiences": {}, "macros": {}, "hidden": [], "looks": {}, "last": {}, "seconds": {},
            "collections": {}, "roblox_friends": {},
            "full_screen": True, "minimize": False, "windows_programs": True, "tiles": "Medium",
            "ember": True, "share_game": True, "ember_user": ""}
GROUPS = ["All", "Games", "Roblox", "Modrinth", "Custom", "Software"]
FILTERS = ["All", "Recent"] + GROUPS[1:]
COLORS = {"Games": "#7fb8ec", "Roblox": "#f58b7c", "Modrinth": "#6fd695", "Custom": "#b9a7f5", "Software": "#f5cf6b"}
TINYREC = library.item("tinyrec", "TinyRec", "Custom", "Built-in macro recorder", "")
EMBER = library.item("ember", "Ember", "Custom", "Built-in chat", "", str(HERE / "ember.png"))
BUILT_IN = [TINYREC, EMBER]
TILES = {"Small": (190, 140), "Medium": (240, 172), "Large": (320, 220)}
GAMES = {"Games", "Roblox", "Modrinth"}
MACRO_TYPES = "Macros (*.trec *.txt *.rec *.json);;All files (*)"
ITEM = Qt.ItemDataRole.UserRole
STYLE = """
QWidget { background: #101820; color: #f2f5f7; font-family: 'Segoe UI'; font-size: 17px; }
QPushButton { background: transparent; border: 2px solid #566878; border-radius: 8px; padding: 10px 20px; font-weight: 600; }
QPushButton:hover { background: #26343f; }
QPushButton:focus, QLineEdit:focus { border-color: white; }
QPushButton#launch { background: #ffc247; color: #101820; border-color: #ffc247; font-size: 20px; font-weight: 800; padding: 10px 34px; }
QPushButton#launch:focus { border-color: white; }
QPushButton:checked { background: #f2f5f7; color: #101820; }
QPushButton:disabled { color: #8494a0; border-color: #3a4a57; background: transparent; }
QLineEdit { background: #18232d; border: 2px solid #3a4a57; border-radius: 8px; padding: 9px 14px; }
QListWidget, QScrollArea { border: 0; outline: 0; }
QScrollBar:vertical { background: transparent; width: 14px; margin: 0; }
QScrollBar::handle:vertical { background: #46586a; border-radius: 5px; min-height: 48px; margin: 0 2px; }
QScrollBar::handle:vertical:hover { background: #6b8196; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle:horizontal { background: #46586a; border-radius: 3px; min-width: 48px; margin: 2px 0; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QCheckBox { spacing: 12px; }
QCheckBox::indicator, QListWidget::indicator { width: 20px; height: 20px; border: 2px solid #8494a0; border-radius: 5px; background: #18232d; }
QCheckBox::indicator:checked, QListWidget::indicator:checked { background: #ffc247; border-color: #ffc247; }
QCheckBox::indicator:focus { border-color: white; }
QComboBox { background: #18232d; border: 2px solid #3a4a57; border-radius: 8px; padding: 9px 14px; }
QComboBox::drop-down { border: 0; width: 30px; }
QDialog QListWidget::item { padding: 7px 4px; }
QComboBox:focus { border-color: white; }
QComboBox QAbstractItemView { background: #18232d; selection-background-color: #46586a; }
QTextBrowser { background: #110b20; border: 0; border-radius: 8px; padding: 8px; }
QFrame#ember { border-radius: 16px; }
QFrame#ember, QFrame#ember QWidget { background: #1c1430; }
QFrame#ember QLineEdit, QFrame#ember QTextBrowser, QFrame#ember QComboBox { background: #110b20; border-color: #64548a; }
QFrame#ember QPushButton { padding: 8px 14px; font-size: 15px; border-color: #64548a; }
QFrame#ember QPushButton:hover { background: #32264d; }
QFrame#hero, QFrame#hero QLabel { background: transparent; }
QFrame#hero QPushButton { background: #1b2833; }
QFrame#hero QPushButton:hover { background: #26343f; }
QFrame#hero QPushButton#launch { background: #ffc247; }
QMenu { background: #18232d; border: 2px solid #3a4a57; padding: 6px; }
QMenu::item { padding: 9px 26px; background: transparent; }
QMenu::item:selected { background: #46586a; }
QLabel#source { color: #ffc247; font-weight: 600; }
QLabel#name { font-size: 46px; font-weight: 800; }
QLabel#note { color: #ccd6dd; }
"""


def load_config():
    config = json.loads(json.dumps(DEFAULTS))
    try:
        saved = json.loads(CONFIG.read_text("utf-8"))
        config.update({k: saved[k] for k, v in DEFAULTS.items() if isinstance(saved.get(k), type(v))})
        # each game used to have one macro
        config["macros"] = {id: [m] if isinstance(m, str) else m for id, m in config["macros"].items()}
    except FileNotFoundError:
        pass
    except (ValueError, AttributeError):
        os.replace(CONFIG, CONFIG.with_suffix(".broken"))       # keep it, so nothing you added is lost for good
    return config


def save_config(config):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    new = CONFIG.with_suffix(".new")
    new.write_text(json.dumps(config, indent=2), "utf-8")
    os.replace(new, CONFIG)


def ago(when, today=None):
    day, today = date.fromtimestamp(when), today or date.today()
    days = (today - day).days
    if days < 2:
        return "today" if days < 1 else "yesterday"
    return f"{days} days ago" if days < 30 else f"{day:%B} {day.day}, {day.year}"


def history(it):
    """"12 hours played, last played yesterday", as much of it as is known."""
    minutes, parts = it["played"], []
    if minutes:
        n, unit = (minutes, "minute") if minutes < 120 else (minutes // 60, "hour")
        parts.append(f"{n:,} {unit}{'s' * (n != 1)} played")
    if it["last"]:
        parts.append(f"last played {ago(it['last'])}")
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]


def is_wide(pic):
    """A banner, rather than a square icon."""
    return pic.width() >= 1.4 * pic.height() > 0


class Hero(QFrame):
    """The panel at the top, with the game's artwork fading in from the right."""

    def __init__(self):
        super().__init__(objectName="hero")
        self.path, self.pic = None, QPixmap()

    def show_art(self, it):
        path = it and (it["hero"] or it["art"])
        if path != self.path:
            self.path, self.pic = path, QPixmap(path or "")
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        shape = QPainterPath()
        shape.addRoundedRect(self.rect().toRectF(), 16, 16)
        p.setClipPath(shape)
        p.fillRect(self.rect(), QColor("#1b2833"))
        if is_wide(self.pic):
            width = self.height() * self.pic.width() // self.pic.height()
            place = QRect(self.width() - width, 0, width, self.height())
            p.drawPixmap(place, self.pic)
            fade = QLinearGradient(max(place.left(), 0), 0, self.width(), 0)
            for at, alpha in ((0, 255), (0.35, 215), (1, 40)):
                fade.setColorAt(at, QColor(27, 40, 51, alpha))
            p.fillRect(place, fade)


class Tiles(QStyledItemDelegate):
    def __init__(self, parent):
        super().__init__(parent)
        self.width, self.height = TILES["Medium"]
        self.icons, self.pictures = QFileIconProvider(), {}

    def picture(self, it):
        key = it["id"], it["art"]
        if key not in self.pictures:
            if it["art"]:
                pic = QPixmap(it["art"])
            elif os.path.isfile(it["target"]):
                pic = self.icons.icon(QFileInfo(it["target"])).pixmap(48, 48)
            else:
                pic = QPixmap()
            self.pictures[key] = pic
        return self.pictures[key]

    def sizeHint(self, option, index):
        room = self.parent().viewport().width() - 2         # tiles share the whole row, with no gap at the end
        return QSize(room // max(1, room // self.width), self.height)

    def paint(self, p, option, index):
        it = index.data(ITEM)
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        box = option.rect.adjusted(10, 10, -10, -10)
        shape = QPainterPath()
        shape.addRoundedRect(box.toRectF(), 12, 12)
        if option.state & QStyle.StateFlag.State_Selected:
            ring = QPainterPath()
            ring.addRoundedRect(box.adjusted(-8, -8, 8, 8).toRectF(), 18, 18)
            gap = QPainterPath()
            gap.addRoundedRect(box.adjusted(-4, -4, 4, 4).toRectF(), 15, 15)
            p.fillPath(ring - gap, QColor("white"))
        p.fillPath(shape, QColor(COLORS[it["group"]]))
        pic = self.picture(it)
        if is_wide(pic):
            p.setClipPath(shape)
            top = QRect(box.left(), box.top(), box.width(), box.height() - 60)
            big = pic.scaled(top.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                             Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(top, big, QRect((big.width() - top.width()) // 2, (big.height() - top.height()) // 2,
                                         top.width(), top.height()))
        elif not pic.isNull():
            side = 64 if it["art"] else 48
            small = pic.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(box.left() + 16, box.top() + 14, small)
        p.setPen(QColor("#101820"))
        if pic.isNull():
            font = QFont(option.font)
            font.setPixelSize(52)
            font.setWeight(QFont.Weight.Black)
            p.setFont(font)
            p.drawText(box.adjusted(16, 10, 0, 0), Qt.AlignmentFlag.AlignTop, it["name"][:1].upper())
        for text, size, weight, y in ((it["name"], 18, QFont.Weight.ExtraBold, 54), (it["source"], 14, QFont.Weight.DemiBold, 28)):
            font = QFont(option.font)
            font.setPixelSize(size)
            font.setWeight(weight)
            p.setFont(font)
            line = QRect(box.left() + 16, box.bottom() - y, box.width() - 32, 24)
            p.drawText(line, Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, line.width()))
        p.restore()


class AddSoftware(QDialog):
    def __init__(self, parent, config):
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("Add software")
        self.resize(820, 680)
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 28, 28, 28)
        box.setSpacing(14)
        self.folders = QLabel(wordWrap=True)
        box.addWidget(self.folders)
        row = QHBoxLayout()
        for text, action in (("Watch a folder", self.watch), ("Stop watching", self.unwatch),
                             ("Pick one program", self.pick), ("Pin a Roblox experience", self.pin)):
            button = QPushButton(text, clicked=action, autoDefault=False)
            row.addWidget(button)
        box.addLayout(row)
        self.found = QListWidget()
        box.addWidget(self.found, 1)
        self.add = QPushButton("Add ticked programs", clicked=self.accept, objectName="launch")
        box.addWidget(self.add, 0, Qt.AlignmentFlag.AlignLeft)
        self.refresh()

    def refresh(self):
        folders = self.config["folders"]
        self.folders.setText("Watching: " + "\n".join(folders) if folders else
                             "Watch the folders where you keep your own programs. New ones show up here to add.")
        self.found.clear()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            programs = dict.fromkeys(p for f in folders for p in library.find_programs(f))
        finally:
            QApplication.restoreOverrideCursor()
        for path in programs:
            if path not in self.config["custom"]:
                row = QListWidgetItem(path, self.found)
                row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                row.setCheckState(Qt.CheckState.Unchecked)
        self.add.setEnabled(self.found.count() > 0)

    def watch(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder with your programs")
        if folder and os.path.normpath(folder) not in self.config["folders"]:
            self.config["folders"].append(os.path.normpath(folder))
            self.refresh()

    def unwatch(self):
        if self.config["folders"]:
            folder, ok = QInputDialog.getItem(self, "Stop watching", "Folder", self.config["folders"], 0, False)
            if ok:
                self.config["folders"].remove(folder)
                self.refresh()

    def pick(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a program", "",
                                              "Programs (*.exe *.bat *.cmd *.pyw *.jar *.lnk);;All files (*)")
        if path and os.path.normpath(path) not in self.config["custom"]:
            self.config["custom"].append(os.path.normpath(path))
            super().accept()

    def pin(self):
        text, ok = QInputDialog.getText(self, "Pin a Roblox experience", "Paste its Roblox link or place ID")
        if not ok:
            return
        place = library.place_id(text)
        if not place:
            QMessageBox.warning(self, "Pin a Roblox experience", "That link has no place ID in it. It should look "
                                "like roblox.com/games/123456/Name.")
            return
        name, ok = QInputDialog.getText(self, "Pin a Roblox experience", "What's it called?")
        if ok:
            self.config["experiences"][place] = name.strip() or f"Roblox {place}"
            super().accept()

    def accept(self):
        rows = [self.found.item(i) for i in range(self.found.count())]
        self.config["custom"] += [r.text() for r in rows if r.checkState() == Qt.CheckState.Checked]
        super().accept()


class Settings(QDialog):
    CHOICES = {"full_screen": "Start in full screen", "minimize": "Minimize P0ltergeist when something launches",
               "windows_programs": "Show Windows programs from the Start menu", "ember": "Show the Ember panel",
               "share_game": "Show Ember friends what I'm playing"}

    def __init__(self, parent, config, items):
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("Settings")
        self.resize(720, 760)
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 28, 28, 28)
        box.setSpacing(12)
        self.boxes = {}
        for key, text in self.CHOICES.items():
            self.boxes[key] = QCheckBox(text, checked=config[key])
            box.addWidget(self.boxes[key])
        self.starts = QCheckBox("Start P0ltergeist when Windows starts", checked=windows.starts_with_windows())
        box.addWidget(self.starts)
        row = QHBoxLayout()
        row.addWidget(QLabel("Tile size"))
        self.tiles = QComboBox()
        self.tiles.setAccessibleName("Tile size")
        self.tiles.addItems(TILES)
        self.tiles.setCurrentText(config["tiles"])
        row.addWidget(self.tiles)
        row.addStretch()
        if config["roblox_friends"]:
            row.addWidget(QPushButton("Forget friends' Roblox accounts", clicked=self.forget_friends, autoDefault=False))
        if parent.updater:
            row.addWidget(QPushButton("Check for updates", clicked=lambda: parent.updater.check(manual=True), autoDefault=False))
        box.addLayout(row)
        box.addSpacing(12)
        box.addWidget(QLabel("Library: untick anything you want hidden"))
        find = QLineEdit(placeholderText="Find in library", clearButtonEnabled=True)
        find.textChanged.connect(self.find)
        box.addWidget(find)
        self.shown = QListWidget()
        self.shown.setAccessibleName("Shown in library")
        for it in sorted(items, key=lambda i: i["name"].lower()):
            line = QListWidgetItem(f"{it['name']}   ({it['source']})", self.shown)
            line.setData(ITEM, it["id"])
            line.setFlags(line.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            line.setCheckState(Qt.CheckState.Unchecked if it["id"] in config["hidden"] else Qt.CheckState.Checked)
        box.addWidget(self.shown, 1)
        row = QHBoxLayout()
        row.addWidget(QPushButton("Save", objectName="launch", clicked=self.accept))
        row.addWidget(QPushButton("Cancel", clicked=self.reject, autoDefault=False))
        row.addStretch()
        box.addLayout(row)

    def forget_friends(self):
        self.config["roblox_friends"].clear()
        self.sender().setEnabled(False)

    def lines(self):
        return [self.shown.item(i) for i in range(self.shown.count())]

    def find(self, text):
        for line in self.lines():
            line.setHidden(text.strip().lower() not in line.text().lower())

    def accept(self):
        self.config.update({key: box.isChecked() for key, box in self.boxes.items()}, tiles=self.tiles.currentText())
        listed = {line.data(ITEM): line.checkState() == Qt.CheckState.Checked for line in self.lines()}
        # things that aren't installed right now stay hidden for when they come back
        self.config["hidden"] = [i for i in self.config["hidden"] if i not in listed] + [i for i, on in listed.items() if not on]
        if self.starts.isChecked() != windows.starts_with_windows():
            try:
                windows.start_with_windows(self.starts.isChecked(), Path(__file__).resolve())
            except (ImportError, OSError) as e:
                QMessageBox.warning(self, "Settings", f"Couldn't change what starts with Windows: {e}")
        super().accept()


class Window(QWidget):
    scanned = pyqtSignal(list)
    game_seen = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.config, self.items, self.recorder = load_config(), [], None
        self.found = BUILT_IN
        self.ember_app = None
        self.setWindowTitle("P0ltergeist")
        self.setWindowIcon(QIcon(str(HERE / "icon.png")))
        page = QVBoxLayout(self)
        page.setContentsMargins(48, 28, 48, 20)
        page.setSpacing(22)

        top = QHBoxLayout()
        title = QLabel("P0ltergeist")
        title.setStyleSheet("font-size: 28px; font-weight: 800")
        self.search = QLineEdit(placeholderText="Search", clearButtonEnabled=True)
        self.search.setFixedWidth(280)
        self.search.setAccessibleName("Search")
        self.search.textChanged.connect(self.fill)
        logo = QLabel()
        logo.setPixmap(QPixmap(str(HERE / "icon.png")).scaled(44, 44, transformMode=Qt.TransformationMode.SmoothTransformation))
        self.clock = QLabel()
        top.addWidget(logo)
        top.addWidget(title)
        top.addSpacing(18)
        top.addWidget(self.clock)
        top.addStretch()
        top.addWidget(self.search)
        for text, action in (("Add software", self.add_software), ("Settings", self.open_settings), ("Refresh", self.scan), ("Power", self.show_power)):
            top.addWidget(QPushButton(text, clicked=action))
        page.addLayout(top)

        self.hero = hero = Hero()
        box = QVBoxLayout(hero)
        box.setContentsMargins(36, 28, 36, 28)
        box.setSpacing(10)
        self.source, self.name, self.note = QLabel(objectName="source"), QLabel(objectName="name"), QLabel(objectName="note")
        for label in (self.source, self.name, self.note):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setMinimumWidth(1)                            # a very long name mustn't stretch the window off the screen
            box.addWidget(label)
        buttons = QHBoxLayout()
        self.go = QPushButton("Launch", objectName="launch", clicked=self.launch)
        self.pin = QPushButton(clicked=self.toggle_pin)
        self.macro = QPushButton(clicked=self.edit_macros)
        self.hide_it = QPushButton("Hide", clicked=self.hide_item)
        self.more = QPushButton("More", clicked=self.show_menu)
        for button in (self.go, self.pin, self.hide_it, self.macro, self.more):
            buttons.addWidget(button)
        buttons.addStretch()
        box.addLayout(buttons)
        middle, left = QHBoxLayout(), QVBoxLayout()
        middle.setSpacing(28)
        left.setSpacing(22)
        middle.addLayout(left, 1)
        self.panel = ember.Panel(self.config["ember_user"], self.find_game)
        self.panel.play.connect(self.play_too)
        self.panel.join.connect(self.join_friend)
        self.panel.open_app.connect(self.open_ember)
        self.panel.signed_in.connect(self.remember_user)
        middle.addWidget(self.panel)
        page.addLayout(middle, 1)
        left.addWidget(hero)

        row, self.filters = QHBoxLayout(), QButtonGroup(self)
        self.filters.buttonClicked.connect(self.fill)
        self.strip = QScrollArea(widgetResizable=True)          # scrolls sideways once there are many collections
        self.strip.setFixedHeight(62)
        self.strip.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        row.addWidget(self.strip, 1)
        row.addWidget(QPushButton("Surprise me", clicked=self.surprise))
        left.addLayout(row)
        self.build_filters()

        self.grid = QListWidget()
        self.grid.setAccessibleName("Library")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setMovement(QListWidget.Movement.Static)
        self.grid.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.grid.setItemDelegate(Tiles(self.grid))
        self.grid.currentItemChanged.connect(self.show_current)
        self.grid.itemActivated.connect(self.launch)            # Enter or double-click
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(lambda at: self.grid.itemAt(at) and self.show_menu())
        left.addWidget(self.grid, 1)

        QShortcut("F11", self, lambda: self.showNormal() if self.isFullScreen() else self.showFullScreen())
        QShortcut("F5", self, self.scan)
        self.scanned.connect(self.on_scanned)
        self.controller = Controller(self)
        # queued: a menu opened straight from the controller's timer would stop that timer
        self.controller.pressed.connect(self.on_controller, Qt.ConnectionType.QueuedConnection)
        self.controller.home.connect(self.come_back)
        QTimer(self, interval=5000, timeout=self.tick).start()
        self.looking, self.playing, self.looked_at, self.unsaved = False, "", time.monotonic(), 0
        self.game_seen.connect(self.on_game)
        QTimer(self, interval=15_000, timeout=self.look_for_game).start()
        self.updater = updater.schedule_check(self, QSettings("P0ltergeist", "P0ltergeist"))
        self.tick()
        self.dress()
        self.apply_settings()
        self.scan()
        self.grid.setFocus()

    def tick(self):
        self.clock.setText(time.strftime("%I:%M %p").lstrip("0"))

    # ----- library -----
    def scan(self):
        self.note.setText("Looking for your games and programs...")
        config = json.loads(json.dumps(self.config))

        def work():
            try:
                self.scanned.emit(library.scan(config))
            except RuntimeError:
                pass                                            # the window closed while it was looking

        threading.Thread(target=work, daemon=True).start()

    def on_scanned(self, items):
        app = next((i for i in items if i["name"].lower() in ("ember", "campfire")), None)
        self.ember_app = app and app["target"]
        # the Start menu's Ember is the same thing as the built-in tile
        self.found = BUILT_IN + [i for i in items if not (i is app and i["group"] == "Software")
                                 and i["name"] != "P0ltergeist"]
        self.dress()
        self.fill()

    def dress(self):
        """Puts your own names and pictures on what was found, and when you last launched each thing from here."""
        looks, last, seconds = (self.config[k] for k in ("looks", "last", "seconds"))
        self.items = [{**i, **looks.get(i["id"], {}), "last": max(i["last"], last.get(i["id"], 0)),
                       "played": i["played"] + seconds.get(i["id"], 0) // 60} for i in self.found]

    def build_filters(self):
        """The built-in filters, then one for each collection."""
        chosen = self.filters.checkedButton()
        chosen = chosen.text() if chosen else "All"
        for button in self.filters.buttons():
            self.filters.removeButton(button)
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        for name in FILTERS + sorted(self.config["collections"], key=str.lower):
            button = QPushButton(name.replace("&", "&&"), checkable=True)
            button.setProperty("filter", name)
            self.filters.addButton(button)
            row.addWidget(button)
            button.setChecked(button.text() == chosen)
        row.addStretch()
        self.strip.setWidget(page)
        if not self.filters.checkedButton():                    # its collection is gone
            self.filters.buttons()[0].setChecked(True)

    def fill(self):
        keep = self.current()
        group, words = self.filters.checkedButton().property("filter"), self.search.text().strip().lower()
        self.strip.ensureWidgetVisible(self.filters.checkedButton())
        members = self.config["collections"].get(group)
        self.grid.clear()
        hidden = self.config["hidden"]
        if group == "Recent":
            items = sorted((i for i in self.items if i["last"]), key=lambda i: -i["last"])
        else:
            items = sorted(self.items, key=lambda i: (i["id"] not in self.config["pins"], i["id"] not in ("ember", "tinyrec"),
                                                      GROUPS.index(i["group"]), i["name"].lower()))
        for it in items:
            if it["id"] in hidden or it["group"] == "Software" and not self.config["windows_programs"]:
                continue
            if (it["id"] in members if members is not None else group in ("All", "Recent", it["group"])) and words in f"{it['name']} {it['source']}".lower():
                row = QListWidgetItem(it["name"], self.grid)
                row.setData(ITEM, it)
                if keep and it["id"] == keep["id"]:
                    self.grid.setCurrentItem(row)
        if self.grid.currentRow() < 0 and self.grid.count():
            self.grid.setCurrentRow(0)
        self.show_current()

    def current(self):
        row = self.grid.currentItem()
        return row.data(ITEM) if row else None

    def show_current(self, *_):
        it = self.current()
        for button in (self.go, self.pin, self.macro, self.hide_it, self.more):
            button.setEnabled(bool(it))
        self.hero.show_art(it)
        self.macro.setVisible(bool(it) and it["id"] not in ("tinyrec", "ember"))
        self.source.setText(it["source"] if it else "")
        self.name.setText(it["name"] if it else "Nothing matches")
        macros = it and self.config["macros"].get(it["id"])
        self.note.setText(". ".join(filter(None, (it and history(it), macros and "Opens TinyRec with " + " or ".join(Path(m).stem for m in macros)))))
        self.macro.setText("Macros" if macros else "Add a macro")
        self.pin.setText("Unpin" if it and it["id"] in self.config["pins"] else "Pin to front")

    def save(self):
        try:
            save_config(self.config)
            self.unsaved = 0
        except OSError as e:
            self.note.setText(f"Couldn't save your changes: {e}")

    # ----- buttons -----
    def launch(self, *_):
        if it := self.current():
            self.start(it)

    def start(self, it):
        if it["id"] == "tinyrec":
            self.note.setText(self.open_tinyrec() or "TinyRec is open.")
            return
        if it["id"] == "ember":
            self.open_ember()
            return
        macro = self.pick_macro(it)
        if macro is None:
            return
        try:
            # programs expect to start in their own folder; shortcuts already say where
            is_program = os.path.isfile(it["target"]) and not it["target"].lower().endswith(".lnk")
            folder = os.path.dirname(it["target"]) if is_program else None
            os.startfile(it["target"], cwd=folder)
        except OSError as e:
            self.note.setText(f"Couldn't start {it['name']}: {e.strerror or e}")
            return
        self.config["last"][it["id"]] = int(time.time())
        self.save()
        self.dress()                                            # Recent picks it up the next time it's shown
        problem = macro and self.open_tinyrec(macro)
        self.note.setText(problem or f"Starting {it['name']}" + (" with its macro loaded in TinyRec." if macro else "..."))
        if self.config["minimize"]:
            self.showMinimized()

    def pick_macro(self, it):
        """The macro to load: "" for none, or None if you closed the list without choosing."""
        macros = self.config["macros"].get(it["id"], [])
        if len(macros) < 2:
            return macros[0] if macros else ""
        menu = QMenu(self)
        for macro in macros:
            menu.addAction(Path(macro).stem).setData(macro)
        menu.addAction("No macro").setData("")
        chosen = menu.exec(self.under(self.go))
        return chosen and chosen.data()

    def under(self, button):
        return button.mapToGlobal(button.rect().bottomLeft())

    def open_tinyrec(self, macro=None):
        """Returns what went wrong, or None. TinyRec stays its own program so its hotkeys work inside games."""
        if self.recorder and self.recorder.poll() is None:
            # two copies would both answer the same hotkeys, and closing one could lose a recording
            return "TinyRec is already open. Close it first to load a different macro." if macro else None
        if macro and not os.path.isfile(macro):
            return f"The game is starting, but its macro is missing: {macro}"
        script = "--tinyrec" if FROZEN else str(HERE / "tinyrec" / "tinyrec.py")
        try:
            self.recorder = subprocess.Popen([sys.executable, script, *([macro] if macro else [])])
        except OSError as e:
            return f"Couldn't open TinyRec: {e}"

    # ----- controller -----
    def on_controller(self, button):
        keys = {"up": Qt.Key.Key_Up, "down": Qt.Key.Key_Down, "left": Qt.Key.Key_Left, "right": Qt.Key.Key_Right}

        def press(widget, key):
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QApplication.sendEvent(widget, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))

        def type_into(field):
            keyboard = Keyboard(self, field)
            if keyboard.exec():
                field.setText(keyboard.text())

        popup, dialog = QApplication.activePopupWidget(), QApplication.activeModalWidget()
        on = QApplication.focusWidget()
        in_panel = not dialog and on is not None and self.panel.isAncestorOf(on)
        if popup:
            key = {**keys, "a": Qt.Key.Key_Return, "b": Qt.Key.Key_Escape}.get(button)
            if key:
                press(popup.focusWidget() or popup, key)
        elif isinstance(dialog, Keyboard):
            dialog.controller(button)
        elif dialog or in_panel:
            on = on if in_panel else dialog.focusWidget() or dialog
            if button in ("b", "lt") and in_panel:
                self.grid.setFocus()
            elif button == "b":
                dialog.reject()
            elif button == "a" and isinstance(on, QLineEdit):
                type_into(on)
            elif button == "a" and isinstance(on, QAbstractButton):
                on.click()
            elif button == "a" and isinstance(on, QComboBox):
                on.showPopup()
            elif button == "a" and isinstance(on, QListWidget):
                press(on, Qt.Key.Key_Space)
            elif button in keys and isinstance(on, QListWidget):
                press(on, keys[button])
            elif button in ("up", "left", "lb", "down", "right", "rb"):       # LB and RB also get you out of a list
                press(on, Qt.Key.Key_Backtab if button in ("up", "left", "lb") else Qt.Key.Key_Tab)
        elif button in keys:
            self.grid.setFocus()
            press(self.grid, keys[button])
        elif button in ("lb", "rb"):
            buttons = self.filters.buttons()
            step = buttons.index(self.filters.checkedButton()) + (1 if button == "rb" else -1)
            buttons[step % len(buttons)].click()
        elif button == "b":
            self.search.clear()
            self.filters.buttons()[0].click()
            self.grid.setFocus()
        elif button == "start":
            self.open_settings()
        elif button == "back":
            type_into(self.search)
        elif button == "rt" and self.panel.isVisible():
            (self.panel.box if self.panel.me else self.panel.user).setFocus()
        elif self.current() and button in ("a", "x", "y"):
            {"a": self.launch, "x": self.toggle_pin, "y": self.show_menu}[button]()

    # ----- Ember -----
    def open_ember(self):
        if not self.ember_app:
            self.panel.show()
            self.note.setText("Couldn't find the Ember app. If you run it from a folder, add it with Add software.")
            return
        try:
            os.startfile(self.ember_app, cwd=os.path.dirname(self.ember_app))
            self.note.setText("Starting Ember...")
        except OSError as e:
            self.note.setText(f"Couldn't start Ember: {e.strerror or e}")

    def find_game(self, game):
        """The library item for a game name from Ember, or None. Ember names games after their folder, so
        "Deaths Door" has to match "Death's Door"."""
        plain = lambda text: re.sub(r"[\W_]", "", text.lower())
        names = (plain(game), plain(game) + "player")               # Roblox's shortcut is called Roblox Player
        id = plain(game) and next((i["id"] for i in self.found if plain(i["name"]) in names), None)
        return next((i for i in self.items if i["id"] == id), None)

    def play_too(self, game):
        it = self.find_game(game)
        if it:
            self.start(it)

    def join_friend(self, name):
        """Roblox puts you in the same server, if your friend's privacy settings let you join them."""
        friends = self.config["roblox_friends"]
        if name not in friends:
            text, ok = QInputDialog.getText(self, f"Join {name}", f"Paste the link to {name}'s Roblox profile.\n"
                                            "You only need to do this once.")
            if not ok:
                return
            user = library.user_id(text)
            if not user:
                self.note.setText("That isn't a Roblox profile link. It should look like roblox.com/users/123456/profile.")
                return
            friends[name] = user
            self.save()
        try:
            os.startfile(f"roblox://userId={friends[name]}")
            self.note.setText(f"Joining {name} on Roblox...")
        except OSError as e:
            self.note.setText(f"Couldn't open Roblox: {e.strerror or e}")

    def remember_user(self, name):
        self.config["ember_user"] = name
        self.save()

    # ----- changing the library -----
    def open_settings(self):
        if Settings(self, self.config, self.items).exec():
            self.save()
            self.apply_settings()

    def apply_settings(self):
        self.panel.setVisible(self.config["ember"])
        self.panel.set_share(self.config["share_game"])
        tiles = self.grid.itemDelegate()
        tiles.width, tiles.height = TILES.get(self.config["tiles"], TILES["Medium"])
        self.fill()

    def hide_item(self):
        row, it = self.grid.currentRow(), self.current()
        self.config["hidden"].append(it["id"])
        self.fill()
        self.grid.setCurrentRow(min(row, self.grid.count() - 1))     # stay where you were, to hide several in a row
        self.note.setText(f"Hid {it['name']}. Bring it back in Settings.")
        self.save()

    def toggle_pin(self):
        pins, id = self.config["pins"], self.current()["id"]
        pins.remove(id) if id in pins else pins.append(id)
        self.fill()
        self.save()

    def edit_macros(self):
        id, all_macros = self.current()["id"], self.config["macros"]
        remove = None
        if id in all_macros:
            menu = QMenu(self)
            menu.addAction("Add another macro...")
            for macro in all_macros[id]:
                menu.addAction(f"Remove {Path(macro).stem}").setData(macro)
            chosen = menu.exec(self.under(self.macro if self.macro.isVisible() else self.more))
            if not chosen:
                return
            remove = chosen.data()
        if remove:
            all_macros[id].remove(remove)
            if not all_macros[id]:
                del all_macros[id]
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Choose a macro you saved in TinyRec", "", MACRO_TYPES)
            if not path:
                return
            if os.path.normpath(path) not in all_macros.setdefault(id, []):
                all_macros[id].append(os.path.normpath(path))
        self.show_current()
        self.save()

    def show_menu(self):
        it, menu = self.current(), QMenu(self)
        menu.addAction(self.pin.text(), self.toggle_pin)
        menu.addAction("Hide", self.hide_item)
        if it["id"] not in ("tinyrec", "ember"):
            menu.addAction(self.macro.text(), self.edit_macros)
        collections = menu.addMenu("Collections")
        for name, members in sorted(self.config["collections"].items()):
            action = collections.addAction(name.replace("&", "&&"), lambda n=name: self.toggle_collection(n))
            action.setCheckable(True)
            action.setChecked(it["id"] in members)
        collections.addAction("New collection...", self.new_collection)
        menu.addSeparator()
        menu.addAction("Change name...", self.change_name)
        menu.addAction("Change picture...", self.change_picture)
        if it["id"] in self.config["looks"]:
            menu.addAction("Undo name and picture changes", lambda: self.set_look(None))
        if os.path.isfile(it["target"]):
            menu.addAction("Show in folder", lambda: subprocess.Popen(f'explorer /select,"{os.path.normpath(it["target"])}"'))
        if it["id"].startswith(("custom:", "roblox:")):
            menu.addAction("Remove from library", self.remove_item)
        menu.exec(self.under(self.more))

    def toggle_collection(self, name):
        """A collection goes away when the last thing leaves it."""
        collections, id = self.config["collections"], self.current()["id"]
        members = collections.setdefault(name, [])
        members.remove(id) if id in members else members.append(id)
        if not members:
            del collections[name]
        self.build_filters()
        self.fill()
        self.save()

    def new_collection(self):
        name, ok = QInputDialog.getText(self, "New collection", "What should it be called?")
        name = name.strip()[:30]
        if not ok or not name:
            return
        if name.lower() in [n.lower() for n in FILTERS + list(self.config["collections"])]:
            self.note.setText(f"There's already a filter called {name}.")
            return
        self.toggle_collection(name)

    def surprise(self):
        """Picks a random game out of what's showing."""
        rows = [i for i in range(self.grid.count()) if i != self.grid.currentRow()]
        rows = [i for i in rows if self.grid.item(i).data(ITEM)["group"] in GAMES] or rows
        if rows:
            self.grid.setCurrentRow(random.choice(rows))
            self.grid.setFocus()

    # ----- power -----
    def show_power(self):
        menu = QMenu(self)
        menu.addAction("Close P0ltergeist", self.close)
        menu.addSeparator()
        for what in ("Sleep", "Restart", "Shut down"):
            menu.addAction(what, lambda w=what: self.power(w))
        menu.exec(self.under(self.sender()))

    def power(self, what):
        if what != "Sleep" and QMessageBox.question(
                self, what, f"{what} this PC? Anything you haven't saved in other programs could be lost.") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            windows.power(what)
        except (OSError, AttributeError) as e:
            self.note.setText(f"Couldn't do that: {e}")

    def come_back(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()
        windows.bring_to_front(int(self.winId()))

    # ----- what's being played -----
    def look_for_game(self):
        if self.looking:
            return
        self.looking = True
        # games.py knows Steam, Epic and Xbox games by their folders; these it has to be told about
        mine = {i["target"]: i["name"] for i in self.found
                if i["target"].lower().endswith(".exe") and i["group"] in ("Games", "Custom")}

        def work():
            try:
                game = games.current_game(mine)
            except Exception:                                   # a program closing while it's being looked at
                game = ""
            try:
                self.game_seen.emit(game)
            except RuntimeError:
                pass                                            # the window closed

        threading.Thread(target=work, daemon=True).start()

    def on_game(self, game):
        now = time.monotonic()
        passed, self.looked_at, self.looking = min(now - self.looked_at, 30), now, False     # 30: the PC may have slept
        it = self.find_game(game)
        self.panel.set_game("" if it and it["group"] == "Custom" else game)
        # Steam and Modrinth keep their own times
        if it and it["source"] not in ("Steam", "Modrinth instance"):
            self.config["seconds"][it["id"]] = self.config["seconds"].get(it["id"], 0) + round(passed)
            self.config["last"][it["id"]] = int(time.time())
            self.unsaved += 1
        if self.unsaved and (self.unsaved >= 4 or game != self.playing):
            self.save()
        if game != self.playing:
            self.playing = game
            self.dress()
            self.fill()

    def closeEvent(self, event):
        self.save()
        super().closeEvent(event)

    def set_look(self, look):
        id, looks = self.current()["id"], self.config["looks"]
        looks[id] = {**looks.get(id, {}), **look} if look else {}
        if not looks[id]:
            del looks[id]
        self.dress()
        self.fill()
        self.save()

    def change_name(self):
        name, ok = QInputDialog.getText(self, "Change name", "Show it as", text=self.current()["name"])
        if ok and name.strip():
            self.set_look({"name": name.strip()})

    def change_picture(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a picture (wide ones fill the tile)", "",
                                              "Pictures (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not path:
            return
        if QPixmap(path).isNull():
            self.note.setText("That picture couldn't be opened.")
            return
        self.set_look({"art": os.path.normpath(path), "hero": None})

    def remove_item(self):
        """Takes it off the page. The program itself stays on the PC."""
        id = self.current()["id"]
        kind, key = id.split(":", 1)
        if kind == "custom":
            self.config["custom"].remove(key)
        else:
            del self.config["experiences"][key]
        for kept in ("macros", "looks", "last", "seconds"):
            self.config[kept].pop(id, None)
        self.config["collections"] = {name: rest for name, ids in self.config["collections"].items()
                                      if (rest := [i for i in ids if i != id])}
        self.build_filters()
        self.found = [i for i in self.found if i["id"] != id]
        self.dress()
        self.fill()
        self.save()

    def add_software(self):
        AddSoftware(self, self.config).exec()
        self.save()
        self.scan()


def run_tinyrec():
    """The installed app has no Python to run tinyrec.py with, so P0ltergeist.exe --tinyrec does it."""
    import tkinter

    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    sys.argv = [str(CONFIG.parent / "tinyrec.py"), *sys.argv[2:]]       # TinyRec keeps its settings next to this
    import tinyrec
    root = tkinter.Tk()
    tinyrec.App(root)
    root.mainloop()


def selftest(report):
    """P0ltergeist.exe --selftest report.txt: the build checks that everything got packed."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication(sys.argv)
    import tinyrec
    ok = all(not QPixmap(str(HERE / n)).isNull() for n in ("icon.png", "ember.png")) and hasattr(tinyrec, "App")
    window = Window()
    app.processEvents()
    window.grab()
    Path(report).write_text(f"{'ok' if ok else 'FAILED'} version {updater.VERSION}", "utf-8")
    os._exit(not ok)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--tinyrec"]:
        sys.exit(run_tinyrec())
    if sys.argv[1:2] == ["--selftest"]:
        selftest(sys.argv[2])
    if sys.platform == "win32":                                 # our own icon on the taskbar, not Python's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ShamanShade.P0ltergeist")
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    window = Window()
    window.showFullScreen() if window.config["full_screen"] else window.showMaximized()
    sys.exit(app.exec())
