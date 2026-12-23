"""python tests/test_app.py [picture.png]   (runs without a screen)"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
home = tempfile.TemporaryDirectory()
os.environ["APPDATA"] = home.name
root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from PyQt6.QtWidgets import QApplication, QFileDialog

import library as lib
loader = importlib.machinery.SourceFileLoader("p0lt", str(root / "P0ltergeist.pyw"))
p0lt = importlib.util.module_from_spec(importlib.util.spec_from_loader("p0lt", loader))
loader.exec_module(p0lt)

tool, macro = Path(home.name, "My Tool.exe"), Path(home.name, "farm.trec")
tool.touch()
macro.touch()
p0lt.save_config({**p0lt.DEFAULTS, "custom": [str(tool)], "experiences": {"1": "My Experience"}})
lib.scan = lambda config: lib.custom(config["custom"]) + lib.experiences(config["experiences"]) + [
    lib.item("steam:10", "A Steam Game With Quite A Long Name", "Games", "Steam", "steam://rungameid/10"),
    lib.item("modrinth:x", "My Pack", "Modrinth", "Modrinth instance", "modrinth://launch/instance/x"),
    lib.item("start:blender", "Blender", "Software", "Windows program", "Blender.lnk"),
    lib.item("start:ember", "Ember", "Software", "Windows program", "Ember.lnk")]
started, opened = [], []
os.startfile = lambda target, cwd=None: started.append((target, cwd))


class Recorder:
    running = True

    def __init__(self, args):
        opened.append(args)

    def poll(self):
        return None if self.running else 0


p0lt.subprocess.Popen = Recorder
app = QApplication([])
app.setStyleSheet(p0lt.STYLE)
w = p0lt.Window()
w.resize(1440, 900)
w.show()
while len(w.items) < 7:
    app.processEvents()


def select(name):
    for i in range(w.grid.count()):
        if w.grid.item(i).text() == name:
            w.grid.setCurrentRow(i)
            return
    raise AssertionError(f"{name} isn't showing")


select("My Experience")
QFileDialog.getOpenFileName = staticmethod(lambda *a: (str(macro), ""))
w.macro.click()                                     # attach a macro, then launch: both open
w.go.click()
assert started == [("roblox://placeId=1", None)] and opened[0][-1] == str(macro), (started, opened)
if len(sys.argv) > 1:
    app.processEvents()
    w.grab().save(sys.argv[1])
w.go.click()                                        # never a second TinyRec
assert len(opened) == 1 and "already open" in w.note.text()
Recorder.running = False
macro.rename(macro.with_suffix(".gone"))
w.go.click()
assert len(opened) == 1 and "missing" in w.note.text()

macro.with_suffix(".gone").rename(macro)
select("My Tool")
w.go.click()
assert started[-1] == (str(tool), home.name)        # your programs start in their own folder
w.pin.click()
assert w.grid.item(0).text() == "My Tool" and w.current()["name"] == "My Tool"
w.remove_item()
saved = p0lt.load_config()
assert saved["custom"] == [] and saved["macros"] == {"roblox:1": [str(macro)]} and tool.exists()

w.search.setText("zzz")
assert w.current() is None and not w.go.isEnabled()
w.search.setText("tinyrec")
assert not w.macro.isVisible()
w.go.click()
assert len(opened) == 2 and opened[1][-1].endswith("tinyrec.py")

d = p0lt.AddSoftware(w, w.config)
w.config["folders"].append(home.name)
d.refresh()
assert d.found.count() == 1
d.found.item(0).setCheckState(p0lt.Qt.CheckState.Checked)
d.accept()
assert w.config["custom"] == [str(tool)]

# hiding: from the page, then back through Settings, which also keeps hidden things that aren't installed
names = lambda: [w.grid.item(i).text() for i in range(w.grid.count())]
w.search.clear()
select("Blender")
w.hide_it.click()
assert "Blender" not in names() and p0lt.load_config()["hidden"] == ["start:blender"]
w.config["hidden"].append("steam:gone")
settings = p0lt.Settings(w, w.config, w.items)
for line in settings.lines():
    line.setCheckState(p0lt.Qt.CheckState.Unchecked if line.text().startswith("My Pack") else p0lt.Qt.CheckState.Checked)
settings.boxes["ember"].setChecked(False)
settings.tiles.setCurrentText("Large")
if len(sys.argv) > 2:
    settings.show()
    app.processEvents()
    settings.grab().save(sys.argv[2])
settings.accept()
w.apply_settings()
assert "Blender" in names() and "My Pack" not in names()
assert w.config["hidden"] == ["steam:gone", "modrinth:x"] and not w.panel.isVisible()
w.config["windows_programs"] = False
w.fill()
assert "Blender" not in names()

# one Ember tile, which starts the installed app; friends' games are found whatever the punctuation
assert names().count("Ember") == 1
select("Ember")
w.go.click()
assert started[-1][0] == "Ember.lnk"
w.found.append(lib.item("steam:9", "Death's Door", "Games", "Steam", "steam://rungameid/9"))
w.dress()
w.play_too("Deaths Door")
assert started[-1][0] == "steam://rungameid/9" and not w.find_game("Nope") and not w.find_game("")

# Recent: what you launched, newest first, and what was played outside P0ltergeist
w.config["last"] = {"ember": 5, "steam:9": 9}
w.dress()
w.filters.buttons()[1].click()
assert names() == ["Death's Door", "Ember"]
today = p0lt.date(2026, 3, 10)
stamp = lambda day: p0lt.time.mktime((2026, 3, day, 12, 0, 0, 0, 0, -1))
assert [p0lt.ago(stamp(n), today) for n in (10, 9, 5)] == ["today", "yesterday", "5 days ago"]
assert p0lt.ago(stamp(1), p0lt.date(2026, 6, 1)) == "March 1, 2026"
assert p0lt.history({"played": 1, "last": 0}) == "1 minute played" and p0lt.history({"played": 0, "last": 0}) == ""
assert p0lt.history({"played": 72000, "last": 0}) == "1,200 hours played"

# your own name and picture, and undoing them
select("Death's Door")
w.set_look({"name": "Door Game"})
assert w.current()["name"] == "Door Game" and w.current()["last"] == 9
w.set_look({"art": str(root / "ember.png")})
assert p0lt.load_config()["looks"]["steam:9"] == {"name": "Door Game", "art": str(root / "ember.png")}
w.set_look(None)
assert w.current()["name"] == "Death's Door" and not w.config["looks"]

# controller: new presses count once, directions repeat, and buttons drive the page, menus and dialogs
from controller import Controller, State, held_buttons
pad = Controller(None)
assert held_buttons(State(buttons=0x1001, lx=-30000, ly=5000)) == {"a", "up", "left"} and not held_buttons(State(lx=9000))
assert pad.update({"a", "up"}, 0.0) and pad.update({"a", "up"}, 0.2) == [] and pad.update({"a", "up"}, 0.5) == ["up"]
assert pad.update(set(), 0.6) == [] and pad.update({"a"}, 0.7) == ["a"]
w.on_controller("b")
assert w.filters.checkedButton().text() == "All"
w.grid.setCurrentRow(0)
w.on_controller("right")
assert w.grid.currentRow() == 1
w.on_controller("rb")
w.on_controller("lb")
w.on_controller("lb")
assert w.filters.checkedButton().text() == "Software"
w.on_controller("b")
select("Death's Door")
before = len(started)
w.on_controller("a")
assert len(started) == before + 1
w.on_controller("x")
assert "steam:9" in w.config["pins"]


def later(*steps):
    for i, step in enumerate(steps, 1):
        p0lt.QTimer.singleShot(i * 60, step)


seen = []
later(lambda: seen.append(QApplication.activePopupWidget()), lambda: w.on_controller("down"), lambda: w.on_controller("a"))
w.on_controller("y")                                # the menu's first line is Unpin
assert seen[0] and "steam:9" not in w.config["pins"]
was = w.config["full_screen"]
later(lambda: w.on_controller("a"), lambda: w.on_controller("down"), lambda: seen.append(QApplication.activeModalWidget().focusWidget().text()),
      lambda: w.on_controller("b"))
w.on_controller("start")
assert seen[1].startswith("Minimize") and w.config["full_screen"] == was

# collections: made from the first thing in them, shown as a filter, gone with the last
p0lt.QInputDialog.getText = staticmethod(lambda *a, **k: ("Horror & more", True))
select("Death's Door")
w.new_collection()
button = lambda name: next((b for b in w.filters.buttons() if b.property("filter") == name), None)
button("Horror & more").click()
assert names() == ["Death's Door"]
p0lt.QInputDialog.getText = staticmethod(lambda *a, **k: ("recent", True))
w.new_collection()
assert "already" in w.note.text() and list(w.config["collections"]) == ["Horror & more"]
w.toggle_collection("Horror & more")
assert not button("Horror & more") and w.filters.checkedButton().text() == "All" and not w.config["collections"]

# surprise: a game, not a program, and not the one you're on
for _ in range(10):
    was = w.current()["id"]
    w.surprise()
    assert w.current()["group"] in p0lt.GAMES and w.current()["id"] != was

# play time: counted for what doesn't keep its own, and Custom programs aren't announced to friends
w.found += [lib.item("epic:1", "Epic One", "Games", "Epic Games", "x"), lib.item("custom:t", "Side Tool", "Custom", "Custom software", "t.exe")]
w.dress()
for game, seconds in (("Epic One", 15), ("Deaths Door", 15), ("Side Tool", 500), ("", 15)):
    w.looked_at = p0lt.time.monotonic() - seconds
    w.on_game(game)
    assert w.panel.playing == ("" if game == "Side Tool" else game)
assert w.config["seconds"] == {"epic:1": 15, "custom:t": 30} and p0lt.load_config()["seconds"]["epic:1"] == 15

# several macros: you pick, "No macro" is a choice, and closing the list starts nothing
second = Path(home.name, "boss.trec")
second.touch()
w.config["macros"]["steam:9"] = [str(macro), str(second)]
select("Death's Door")
later(lambda: w.on_controller("down"), lambda: w.on_controller("down"), lambda: w.on_controller("a"))
w.launch()
assert opened[-1][-1] == str(second)
count = len(started)
later(lambda: w.on_controller("b"))
w.launch()
assert len(started) == count
p0lt.save_config({**p0lt.DEFAULTS, "macros": {"a": "old.trec"}})
assert p0lt.load_config()["macros"] == {"a": ["old.trec"]}          # settings from before there could be several

# joining a friend on Roblox asks for their profile once
p0lt.QInputDialog.getText = staticmethod(lambda *a, **k: ("roblox.com/users/42/profile", True))
w.join_friend("pal")
p0lt.QInputDialog.getText = None
w.join_friend("pal")
assert [t for t, _ in started[-2:]] == ["roblox://userId=42"] * 2

# typing with the controller, into search and a masked password
w.search.clear()
later(*[lambda b=b: w.on_controller(b) for b in ("right", "a", "lb", "a", "x", "y", "rb", "down", "a", "start")])
w.on_controller("back")
assert w.search.text() == "w _", w.search.text()                    # w, W deleted, space, then the first symbol below
w.search.clear()
w.config["ember"] = True
w.apply_settings()
app.setActiveWindow(w) if hasattr(app, "setActiveWindow") else w.activateWindow()
app.processEvents()
w.on_controller("rt")
if QApplication.focusWidget() is w.panel.user:
    w.on_controller("down")
    assert QApplication.focusWidget() is w.panel.password
    later(lambda: seen.append(QApplication.activeModalWidget().line.echoMode()), lambda: w.on_controller("b"))
    w.on_controller("a")
    assert seen[-1] == w.panel.password.echoMode() != w.search.echoMode()
    w.activateWindow()                              # there's no real desktop here to do this
    app.processEvents()
    w.on_controller("b")
    assert QApplication.focusWidget() is w.grid

# View + Menu, held for a second, calls P0ltergeist back once
assert held_buttons(State(rt=200)) == {"rt"}
hold = {"back", "start"}
assert [pad.held_home(hold, t) for t in (0, 0.5, 1.1, 2)] == [False, False, True, False] and not pad.held_home({"back"}, 3)
if len(sys.argv) > 3:
    w.resize(1920, 1080)
    p0lt.QTimer.singleShot(200, lambda: (QApplication.activeModalWidget().grab().save(sys.argv[3]), w.on_controller("b")))
    w.on_controller("back")

p0lt.CONFIG.write_text("{broken")                   # a damaged file is set aside, not wiped
assert p0lt.load_config() == p0lt.DEFAULTS and p0lt.CONFIG.with_suffix(".broken").exists()
print("app tests pass")
