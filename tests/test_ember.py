"""python tests/test_ember.py path/to/Ember [picture.png]   (signs in to a real Ember server on this PC)"""
import asyncio
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
root = Path(__file__).resolve().parent.parent
repo = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(root), str(repo / "tests")]
from PyQt6.QtWidgets import QApplication, QPushButton
from test_server import C, free_port

import ember

ember.PORT = free_port()
ember.HOST = "127.0.0.1"
both = "PANEL_MAY" in (repo / "server.py").read_text("utf-8")      # does this server let the panel sit beside the app?
folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
server = subprocess.Popen([sys.executable, str(repo / "server.py"), "--nogui", "--signup", "open", "--host", "127.0.0.1", "--port", str(ember.PORT), "--db",
                           os.path.join(folder.name, "x.db")], cwd=folder.name)
app = QApplication([])


def until(check):
    end = time.monotonic() + 15
    while not check():
        assert time.monotonic() < end, "took too long"
        app.processEvents()
        time.sleep(0.01)


async def pump(task):
    task = asyncio.ensure_future(task)
    while not task.done():
        app.processEvents()
        await asyncio.sleep(0.01)
    return task.result()


async def main():
    for _ in range(100):
        try:
            friend = await C(ember.PORT).open()
            break
        except OSError:
            await asyncio.sleep(0.1)
    await friend.login("friend")
    me = await C(ember.PORT).open()                          # the desktop app, already signed in
    await me.login("tester")
    me.send(t="friend_request", to="friend")
    await friend.wait_for("friends", requests=["tester"])
    friend.send(t="friend_respond", user="tester", accept=True)
    friend.send(t="activity", text="Roblox" if both else "Terraria")
    friend.send(t="msg", room="#general", text="hi <b>there</b>")
    await friend.wait_for("msg")

    played = []
    p = ember.Panel("tester", lambda game: game == "Terraria")
    p.play.connect(played.append)
    p.join.connect(lambda name: played.append("join " + name))
    p.set_game("Cuphead")
    p.resize(370, 900)
    p.show()
    p.password.setText("wrong-one")
    p.sign_in()
    until(lambda: "Wrong password" in p.status.text())
    p.password.setText("secret")
    p.sign_in()
    until(lambda: p.me and p.friends and p.messages and p.game)
    assert (await pump(friend.wait_for("user_update", activity="Cuphead")))["name"] == "tester"
    if both:
        friend.send(t="msg", room="#general", text="to both")
        await pump(me.wait_for("msg", text="to both"))
        until(lambda: len(p.messages) == 2)
        p.messages.pop()
        await friend.wait_for("msg", text="to both")
    else:
        assert (await me.wait_for("kicked"))["reason"].startswith("Logged in")
    assert not p.password.text() and "<b>there</b>" in p.view.toPlainText()
    label = "Join" if both else "Play it too"
    until(lambda: any(b.text() == label for b in p.people.findChildren(QPushButton)))
    next(b for b in p.people.findChildren(QPushButton) if b.text() == label).click()
    assert played == ["join friend" if both else "Terraria"]

    p.box.setText("hello from P0ltergeist")
    p.say()
    assert (await pump(friend.wait_for("msg")))["text"] == "hello from P0ltergeist"
    until(lambda: len(p.messages) == 2)
    if len(sys.argv) > 2:
        p.grab().save(sys.argv[2])
    p.where.setCurrentText("@friend")
    p.box.setText("just you")
    p.say()
    assert (await pump(friend.wait_for("dm")))["text"] == "just you"
    until(lambda: [m["text"] for m in p.messages] == ["just you"])
    p.set_share(False)
    assert (await pump(friend.wait_for("user_update")))["activity"] == ""

    again = await C(ember.PORT).open()                       # opening the desktop app signs the panel out
    await pump(again.login("tester"))
    if both:
        friend.send(t="dm", to="tester", text="still on both")
        until(lambda: p.messages[-1]["text"] == "still on both")
        await pump(again.wait_for("dm", text="still on both"))
    else:
        until(lambda: not p.me)
        assert "another location" in p.status.text(), p.status.text()
        assert p.pages.currentIndex() == 0
    print("ember tests pass")


try:
    asyncio.run(main())
finally:
    server.kill()
    server.wait()
