"""Xbox-style controllers (XInput, part of Windows). Emits pressed("a"), pressed("up") and so on."""
import ctypes
import sys
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication

BUTTONS = {"up": 0x1, "down": 0x2, "left": 0x4, "right": 0x8, "start": 0x10, "back": 0x20, "lb": 0x100, "rb": 0x200,
           "a": 0x1000, "b": 0x2000, "x": 0x4000, "y": 0x8000}
REPEATS = {"up", "down", "left", "right"}       # these keep going while held
FIRST_REPEAT, REPEAT, STICK, TRIGGER = 0.4, 0.12, 16000, 128
HOME, HOLD = {"back", "start"}, 1.0           # held together this long, even in a game: back to P0ltergeist


class State(ctypes.Structure):
    _fields_ = [("packet", ctypes.c_uint32), ("buttons", ctypes.c_uint16), ("lt", ctypes.c_uint8), ("rt", ctypes.c_uint8),
                ("lx", ctypes.c_int16), ("ly", ctypes.c_int16), ("rx", ctypes.c_int16), ("ry", ctypes.c_int16)]


def held_buttons(s):
    held = {name for name, bit in BUTTONS.items() if s.buttons & bit}
    held |= {name for name, pull in (("lt", s.lt), ("rt", s.rt)) if pull > TRIGGER}
    if max(abs(s.lx), abs(s.ly)) > STICK:       # the stronger direction wins, so diagonals don't jump about
        held.add(("right" if s.lx > 0 else "left") if abs(s.lx) > abs(s.ly) else ("up" if s.ly > 0 else "down"))
    return held


class Controller(QObject):
    pressed = pyqtSignal(str)
    home = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.next, self.pad, self.search_at, self.dll, self.home_at = {}, None, 0.0, None, None
        if sys.platform == "win32":
            for name in ("xinput1_4", "xinput9_1_0"):
                try:
                    self.dll = ctypes.WinDLL(name)
                    break
                except OSError:
                    pass
        if self.dll:
            QTimer(self, interval=30, timeout=self.poll).start()

    def poll(self):
        now, state = time.monotonic(), State()
        if self.pad is None:
            if now < self.search_at:            # asking about controllers that aren't there is slow
                return
            self.search_at = now + 2
            self.pad = next((i for i in range(4) if self.dll.XInputGetState(i, ctypes.byref(state)) == 0), None)
        elif self.dll.XInputGetState(self.pad, ctypes.byref(state)) != 0:
            self.pad = None
        held = held_buttons(state) if self.pad is not None else set()
        if self.held_home(held, now):
            self.home.emit()
        for name in self.update(held, now):
            if QApplication.activeWindow():     # not while you're playing something
                self.pressed.emit(name)

    def held_home(self, held, now):
        """True once each time both buttons have been held long enough."""
        if not HOME <= held:
            self.home_at = None
        elif self.home_at is None:
            self.home_at = now + HOLD
        elif now >= self.home_at:
            self.home_at = float("inf")
            return True
        return False

    def update(self, held, now):
        """Buttons that count as pressed right now: new ones, and directions held long enough to repeat."""
        fire = [b for b in held if b not in self.next or b in REPEATS and now >= self.next[b]]
        for b in fire:
            self.next[b] = now + (REPEAT if b in self.next else FIRST_REPEAT)
        self.next = {b: at for b, at in self.next.items() if b in held}
        return fire
