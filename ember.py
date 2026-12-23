"""The Ember panel: friends, chat and "Playing ..." using the same connection the Ember app uses."""
import html
import json
import socket
import threading

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                             QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

HOST, PORT = "campfire-gh0st.duckdns.org", 55555        # same as Ember's campfire_config.py
MAX_LINE = 4 * 1024 * 1024
CHANGES = {"msg_deleted", "msg_edited", "cleared"}      # something in a conversation changed: load it again


class Connection(QObject):
    received = pyqtSignal(dict)
    closed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.sock, self.lock, self.closing = None, threading.Lock(), False

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def open(self):
        """This PC first: from inside your own network the public address usually can't be reached."""
        for host, wait in (("127.0.0.1", 0.8), (HOST, 8)):
            sock = None
            try:
                sock = socket.create_connection((host, PORT), wait)
                stream = sock.makefile("rb")
                first = json.loads(stream.readline(65536))
                if first["t"] in ("hello", "kicked"):
                    sock.settimeout(None)
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                    return sock, stream, first
            except (OSError, ValueError, KeyError, TypeError):
                pass
            if sock:
                sock.close()
        return None

    def run(self):
        found = self.open()
        try:
            if not found:
                self.closed.emit("Couldn't reach the Ember server. It may be off right now.")
                return
            self.sock, stream, msg = found
            if self.closing:
                self.sock.close()
                return
            self.received.emit(msg)
            try:
                while line := stream.readline(MAX_LINE):
                    msg = json.loads(line)
                    if isinstance(msg, dict):
                        self.received.emit(msg)
            except (OSError, ValueError):
                pass
            if not self.closing:
                self.closed.emit("Lost the connection to Ember.")
        except RuntimeError:
            pass                                        # the window closed

    def send(self, **msg):
        try:
            with self.lock:
                self.sock.sendall((json.dumps(msg) + "\n").encode())
        except (OSError, AttributeError):
            pass                                        # the reading side reports a lost connection

    def close(self):
        self.closing = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except (OSError, AttributeError):
            pass


class Panel(QFrame):
    play = pyqtSignal(str)          # a friend's game, to start here too
    join = pyqtSignal(str)          # a friend who is on Roblox
    open_app = pyqtSignal()
    signed_in = pyqtSignal(str)

    def __init__(self, username, can_play):
        super().__init__(objectName="ember")
        self.can_play = can_play                        # game name -> is it in this library?
        self.conn, self.me, self.share = None, "", True
        self.playing = self.game = ""                   # what's running here, and what friends were told
        self.friends, self.online, self.messages = [], {}, []
        self.setFixedWidth(370)
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 22, 22, 22)
        box.setSpacing(14)
        top = QHBoxLayout()
        title = QLabel("Ember")
        title.setStyleSheet("font-size: 26px; font-weight: 800")
        top.addWidget(title, 1)
        top.addWidget(QPushButton("Full app", clicked=self.open_app))
        box.addLayout(top)
        self.status = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        box.addWidget(self.status)
        self.pages = QStackedWidget()
        box.addWidget(self.pages, 1)

        login = QWidget()
        form = QVBoxLayout(login)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(12)
        self.user = QLineEdit(username, placeholderText="Username")
        self.password = QLineEdit(placeholderText="Password", echoMode=QLineEdit.EchoMode.Password)
        self.enter = QPushButton("Sign in", clicked=self.sign_in)
        for field in (self.user, self.password):
            field.returnPressed.connect(self.sign_in)
            form.addWidget(field)
        form.addWidget(self.enter)
        form.addWidget(QLabel("Your password isn't saved. If your Ember server is older than December 2026, signing in "
                              "here signs you out of the Ember app.", wordWrap=True))
        form.addStretch()
        self.pages.addWidget(login)

        chat = QWidget()
        page = QVBoxLayout(chat)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(12)
        self.people = QScrollArea(widgetResizable=True)
        self.people.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page.addWidget(self.people, 2)
        self.where = QComboBox()
        self.where.setAccessibleName("Channel or friend")
        self.where.currentIndexChanged.connect(self.load)
        page.addWidget(self.where)
        self.view = QTextBrowser(openLinks=False, tabChangesFocus=True)
        page.addWidget(self.view, 3)
        self.box = QLineEdit(placeholderText="Message", maxLength=2000)
        self.box.returnPressed.connect(self.say)
        row = QHBoxLayout()
        row.addWidget(self.box, 1)
        row.addWidget(QPushButton("Send", clicked=self.say))
        page.addLayout(row)
        page.addWidget(QPushButton("Sign out", clicked=lambda: self.leave("Signed out.")))
        self.pages.addWidget(chat)

        QTimer(self, interval=30_000, timeout=lambda: self.me and self.conn.send(t="ping")).start()

    # ----- signing in and out -----
    def sign_in(self):
        if self.conn or not self.user.text().strip() or not self.password.text():
            return
        self.enter.setEnabled(False)
        self.status.setText("Connecting...")
        self.conn = Connection()
        self.conn.received.connect(self.on_message)
        self.conn.closed.connect(self.on_closed)
        self.conn.start()

    def leave(self, why):
        if self.conn:
            self.conn.close()
        self.conn, self.me, self.game = None, "", ""
        self.enter.setEnabled(True)
        self.pages.setCurrentIndex(0)
        self.status.setText(why)

    def on_closed(self, why):
        if self.conn and self.sender() is self.conn:
            self.leave(why)

    # ----- messages from the server -----
    def on_message(self, m):
        if not self.conn or self.sender() is not self.conn:              # left over from a connection we already closed
            return
        kind = m.get("t")
        if kind == "hello":
            self.conn.send(t="login", user=self.user.text().strip(), **{"pass": self.password.text()},
                           companion=True)              # newer servers let this sit beside the Ember app
        elif kind == "login_fail":
            self.leave("Make your account in the Ember app first." if m.get("need_rules")
                       else m.get("reason", "Couldn't sign in."))
        elif kind == "kicked":
            self.leave(m.get("reason", "Signed out by the server."))
        elif kind == "login_ok":
            self.password.clear()
            self.me = m["user"]
            self.online = {u["name"]: u for u in m["users"]}
            self.friends, self.rooms = [], m["rooms"]
            self.pages.setCurrentIndex(1)
            self.fill_places()
            self.show_status()
            self.signed_in.emit(self.me)
            self.set_game(self.playing)
        elif kind == "friends":
            self.friends = m["friends"]
            self.fill_places()
            self.fill_people()
        elif kind in ("user_join", "user_update"):
            if m["name"] in self.online or m.get("old") in self.online or kind == "user_join":
                self.online.pop(m.get("old"), None)
                self.online[m["name"]] = m
            if m.get("old") == self.me:
                self.me = m["name"]
            self.fill_people()
        elif kind == "user_leave":
            self.online.pop(m["name"], None)
            self.fill_people()
        elif kind == "rooms":
            self.rooms = m["rooms"]
            self.fill_places()
        elif kind in ("history", "dm_history"):
            if self.place() == (m.get("room") or "@" + m.get("with", "")):
                self.messages = m["messages"]
                self.show_messages()
        elif kind == "msg" and m["room"] == self.place():
            self.messages.append(m)
            self.show_messages()
        elif kind == "dm" and self.place() in ("@" + m["from"], "@" + m["to"]) and self.me in (m["from"], m["to"]):
            if m["from"] == self.me or self.place() == "@" + m["from"]:
                self.messages.append({**m, "user": m["from"]})
                self.show_messages()
        elif kind in CHANGES:
            self.load()
        elif kind == "error":
            self.status.setText(m.get("msg", "Something went wrong."))

    # ----- friends -----
    def fill_people(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 6, 0)
        box.setSpacing(10)
        if not self.friends:
            box.addWidget(QLabel("Add friends in the Ember app and they'll show up here.", wordWrap=True))
        for f in sorted(self.friends, key=lambda f: (not f["online"], f["name"].lower())):
            game = self.online.get(f["name"], {}).get("activity", "") if f["online"] else ""
            row = QHBoxLayout()
            text = QLabel(f"{f['name']}\n" + (f"Playing {game}" if game else "Online" if f["online"] else "Offline"),
                          textFormat=Qt.TextFormat.PlainText, wordWrap=True)
            text.setStyleSheet(f"color: {'#8fe0ae' if game else '#f2f5f7' if f['online'] else '#a99cc4'}")
            row.addWidget(text, 1)
            if game == "Roblox":
                row.addWidget(QPushButton("Join", clicked=lambda _, n=f["name"]: self.join.emit(n)))
            elif game and self.can_play(game):
                row.addWidget(QPushButton("Play it too", clicked=lambda _, g=game: self.play.emit(g)))
            box.addLayout(row)
        box.addStretch()
        self.people.setWidget(page)

    # ----- chat -----
    def place(self):
        return self.where.currentText()

    def fill_places(self):
        keep = self.place()
        self.where.blockSignals(True)
        self.where.clear()
        self.where.addItems(self.rooms + ["@" + f["name"] for f in self.friends])
        self.where.setCurrentIndex(max(self.where.findText(keep), 0))
        self.where.blockSignals(False)
        if self.place() != keep:
            self.load()

    def load(self, *_):
        self.messages = []
        self.show_messages()
        place = self.place()
        if place.startswith("@"):
            self.conn.send(t="dm_history", **{"with": place[1:]})
        elif place:
            self.conn.send(t="history", room=place)

    def show_messages(self):
        lines = []
        for m in self.messages[-100:]:
            text = html.escape(m.get("text") or "").replace("\n", "<br>")
            if m.get("file"):
                text += ("<br>" if text else "") + "<i>[file: open the full app to see it]</i>"
            lines.append(f'<p style="margin:0 0 10px"><b style="color:#6fdbe6">{html.escape(m["user"])}</b><br>{text}</p>')
        self.view.setHtml("".join(lines))
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())

    def say(self):
        text, place = self.box.text().strip(), self.place()
        if text and place:
            self.conn.send(**({"t": "dm", "to": place[1:]} if place.startswith("@") else {"t": "msg", "room": place}), text=text)
            self.box.clear()

    # ----- what you're playing -----
    def set_share(self, on):
        self.share = on
        self.set_game(self.playing)

    def set_game(self, game):
        self.playing = game
        tell = game if self.share else ""
        if self.me and tell != self.game:
            self.game = tell
            self.conn.send(t="activity", text=tell)
            self.show_status()

    def show_status(self):
        self.status.setText(f"{self.me}: " + (f"playing {self.game}" if self.game else "online"))
