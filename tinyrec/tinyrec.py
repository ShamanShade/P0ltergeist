"""
TinyRec - a small TinyTask-style macro recorder with custom hotkeys.

Setup:   pip install pynput
Run:     python tinyrec.py            (or: python tinyrec.py mymacro.json)
Build:   pip install pyinstaller
         pyinstaller --onefile --noconsole --name TinyRec tinyrec.py
"""
import gzip
import json
import os
import queue
import re
import struct
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from pynput import keyboard, mouse
from pynput.keyboard import Key, KeyCode, Controller as KeyController
from pynput.mouse import Button, Controller as MouseController

# Make recorded coordinates match the real screen on scaled (125%/150%) displays.
if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
CONFIG_PATH = os.path.join(APP_DIR, "tinyrec_config.json")
DEFAULT_CONFIG = {
    "hotkeys": {
        "record": "ctrl+shift+alt+r",
        "play": "ctrl+shift+alt+p",
        "stop": "ctrl+shift+alt+s",
    },
    "speed": 1.0,
    "loops": 1,              # 0 = loop forever
    "record_moves": True,
    "always_on_top": True,
    "game_mode": False,      # record raw mouse movement (Roblox camera etc.)
    "window_pos": "",
}
FILE_TYPES = [("TinyRec macro", "*.trec"), ("TinyRec script (editable)", "*.txt"),
              ("TinyTask recording", "*.rec"), ("Old TinyRec JSON", "*.json"), ("All files", "*.*")]
ACTION_LABELS = {
    "record": "Start / stop recording",
    "play": "Start / stop playback",
    "stop": "Stop everything",
}

MODS = {
    "ctrl": "ctrl", "ctrl_l": "ctrl", "ctrl_r": "ctrl",
    "shift": "shift", "shift_l": "shift", "shift_r": "shift",
    "alt": "alt", "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt",
    "cmd": "win", "cmd_l": "win", "cmd_r": "win",
}
MOD_ORDER = ["ctrl", "shift", "alt", "win"]


# ---------- key helpers ----------
def key_name(key):
    """Readable, stable name for hotkey matching (ignores Ctrl turning 'r' into '\\x12')."""
    if isinstance(key, Key):
        name = key.name
    else:
        vk = getattr(key, "vk", None)
        char = getattr(key, "char", None)
        if vk is not None and (0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A):
            name = chr(vk).lower()
        elif char and char.isprintable():
            name = char.lower()
        elif vk is not None:
            name = f"vk{vk}"
        else:
            name = "unknown"
    return MODS.get(name, name)


def key_to_data(key):
    if isinstance(key, Key):
        return {"k": key.name}
    return {"vk": getattr(key, "vk", None), "c": getattr(key, "char", None)}


def data_to_key(d):
    if "k" in d:
        return Key[d["k"]]
    if d.get("vk") is not None:
        return KeyCode.from_vk(d["vk"])
    return KeyCode.from_char(d["c"])


# ---------- TinyTask .rec files ----------
# A .rec is a headerless list of 20-byte Windows EVENTMSG records:
# message, paramL, paramH, time (ms tick), hwnd  -- all little-endian 32-bit.
REC = struct.Struct("<IiiII")
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_MOUSEMOVE = 0x200
REC_BUTTONS = {0x201: ("left", True), 0x202: ("left", False),
               0x204: ("right", True), 0x205: ("right", False),
               0x207: ("middle", True), 0x208: ("middle", False)}
BUTTON_MSGS = {v: k for k, v in REC_BUTTONS.items()}
EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E,
                0x5B, 0x5C, 0x5D, 0x6F, 0x90, 0xA3, 0xA5}


def read_rec(data):
    if len(data) % REC.size:
        raise ValueError("not a TinyTask .rec file (size isn't a multiple of 20 bytes)")
    events, t0 = [], None
    for msg, pl, ph, tick, _ in REC.iter_unpack(data):
        t0 = tick if t0 is None else t0
        t = round(((tick - t0) & 0xFFFFFFFF) / 1000, 4)  # & handles tick-counter wraparound
        if msg == WM_MOUSEMOVE:
            events.append(["move", t, pl, ph])
        elif msg in REC_BUTTONS:
            name, down = REC_BUTTONS[msg]
            events.append(["click", t, pl, ph, name, down])
        elif msg in (WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP):
            events.append(["key", t, {"vk": pl & 0xFF, "c": None},
                           msg in (WM_KEYDOWN, WM_SYSKEYDOWN)])
        # shortcut: wheel and other messages are skipped, decode them if a real .rec shows the layout
    return events


def event_vk(d):
    if d.get("vk") is not None:
        return d["vk"]
    if "k" in d:
        return getattr(Key[d["k"]].value, "vk", None)
    return None


def scan_code(vk):
    if sys.platform == "win32":
        import ctypes
        return ctypes.windll.user32.MapVirtualKeyW(vk, 0) & 0xFF
    return 0


def write_rec(events):
    """Returns (bytes, number of events that .rec can't hold, e.g. scrolls)."""
    out, skipped, base = bytearray(), 0, 0x100000
    for ev in events:
        tick = base + int(ev[1] * 1000)
        if ev[0] == "move":
            out += REC.pack(WM_MOUSEMOVE, ev[2], ev[3], tick, 0)
        elif ev[0] == "click" and (ev[4], ev[5]) in BUTTON_MSGS:
            out += REC.pack(BUTTON_MSGS[(ev[4], ev[5])], ev[2], ev[3], tick, 0)
        elif ev[0] == "key" and event_vk(ev[2]) is not None:
            vk = event_vk(ev[2])
            pl = vk | (scan_code(vk) << 8)
            ph = 1 | (0x8000 if vk in EXTENDED_VKS else 0)
            out += REC.pack(WM_KEYDOWN if ev[3] else WM_KEYUP, pl, ph, tick, 0)
        else:
            skipped += 1
    return bytes(out), skipped


# ---------- TinyRec .trec files (gzipped JSON, delays between events, screen size) ----------
def screen_info():
    # shortcut: primary monitor only, store the full virtual desktop if multi-monitor macros need it
    if sys.platform == "win32":
        import ctypes
        u = ctypes.windll.user32
        return [u.GetSystemMetrics(0), u.GetSystemMetrics(1)]
    return None


def write_trec(events):
    prev, out = 0.0, []
    for ev in events:
        out.append([ev[0], round(ev[1] - prev, 4), *ev[2:]])
        prev = ev[1]
    doc = {"app": "TinyRec", "format": "trec", "version": 1,
           "screen": screen_info(), "events": out}
    return gzip.compress(json.dumps(doc, separators=(",", ":")).encode("utf-8"))


def read_trec(data):
    """Returns (events, recorded screen size or None). Plain, unzipped JSON also works."""
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    doc = json.loads(data)
    t, events = 0.0, []
    for ev in doc["events"]:
        t += ev[1]
        events.append([ev[0], round(t, 4), *ev[2:]])
    return events, doc.get("screen")


def rescale(events, sx, sy):
    for ev in events:
        if ev[0] in ("move", "click", "scroll"):
            ev[2], ev[3] = round(ev[2] * sx), round(ev[3] * sy)


# ---------- .txt scripts (hand-editable) ----------
SCRIPT_HELP = [
    "# TinyRec script. One command per line, # starts a comment.",
    "#   wait SECONDS            move X Y             moveby DX DY   (game mode / camera)",
    "#   click BUTTON X Y        down BUTTON X Y      up BUTTON X Y   (left/right/middle)",
    "#   scroll X Y DX DY        type some text here",
    "#   key NAME                keydown NAME         keyup NAME",
    "#   NAME = a letter or digit, a key like enter/space/shift/ctrl_l/f5/up, vkNN or uNN (unicode)",
]


def key_label(d):
    if "k" in d:
        return d["k"]
    vk, c = d.get("vk"), d.get("c")
    if vk is not None:
        return chr(vk).lower() if (0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A) else f"vk{vk}"
    # letters/digits as uNN so 'A' typed with shift doesn't come back as the plain A key
    return c if c and c.isprintable() and not c.isspace() and not c.isalnum() else f"u{ord(c or '?')}"


def parse_key(name):
    if name in Key.__members__:
        return {"k": name}
    if len(name) == 1:
        if name.isascii() and name.isalnum():
            return {"vk": ord(name.upper()), "c": None}
        return {"vk": None, "c": name}
    m = re.fullmatch(r"(vk|u)(\d+)", name)
    if m:
        n = int(m[2])
        return {"vk": n, "c": None} if m[1] == "vk" else {"vk": None, "c": chr(n)}
    raise ValueError(f"unknown key '{name}'")


def write_script(events):
    lines, prev = list(SCRIPT_HELP) + [""], 0.0
    for ev in events:
        gap, prev = ev[1] - prev, ev[1]
        if gap >= 0.001:
            lines.append("wait " + f"{gap:.3f}".rstrip("0").rstrip("."))
        typ = ev[0]
        if typ == "move":
            lines.append(f"move {ev[2]} {ev[3]}")
        elif typ == "rel":
            lines.append(f"moveby {ev[2]} {ev[3]}")
        elif typ == "click":
            lines.append(f"{'down' if ev[5] else 'up'} {ev[4]} {ev[2]} {ev[3]}")
        elif typ == "scroll":
            lines.append(f"scroll {ev[2]} {ev[3]} {ev[4]} {ev[5]}")
        elif typ == "key":
            lines.append(f"{'keydown' if ev[3] else 'keyup'} {key_label(ev[2])}")
    return "\n".join(lines) + "\n"


def read_script(text):
    events, t = [], 0.0
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        cmd, _, rest = line.partition(" ")
        cmd, args = cmd.lower(), rest.split()
        try:
            if cmd == "wait":
                t += max(0.0, float(args[0]))
            elif cmd == "move":
                events.append(["move", round(t, 4), int(args[0]), int(args[1])])
            elif cmd == "moveby":
                events.append(["rel", round(t, 4), int(args[0]), int(args[1])])
            elif cmd in ("click", "down", "up"):
                b, x, y = args[0].lower(), int(args[1]), int(args[2])
                if b not in ("left", "right", "middle"):
                    raise ValueError(f"unknown button '{b}'")
                for down in ((True, False) if cmd == "click" else (cmd == "down",)):
                    events.append(["click", round(t, 4), x, y, b, down])
            elif cmd == "scroll":
                x, y, dx, dy = map(int, args[:4])
                events.append(["scroll", round(t, 4), x, y, dx, dy])
            elif cmd in ("key", "keydown", "keyup"):
                d = parse_key(args[0])
                for down in ((True, False) if cmd == "key" else (cmd == "keydown",)):
                    events.append(["key", round(t, 4), d, down])
            elif cmd == "type":
                for ch in rest:
                    d = {"vk": None, "c": ch}
                    events += [["key", round(t, 4), d, True], ["key", round(t + 0.01, 4), d, False]]
                    t += 0.02
            else:
                raise ValueError(f"unknown command '{cmd}'")
        except (IndexError, ValueError) as e:
            raise ValueError(f"line {n} ({line}): {e}") from None
    return events


def macro_seconds(events):
    return max((ev[1] for ev in events), default=0.0)


def macro_length(events):
    """Length of one play-through at 1x speed, like 0:07.3 or 1:02:05.0."""
    return fmt_secs(macro_seconds(events))


def fmt_secs(secs):
    h, rem = divmod(max(secs, 0.0), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:04.1f}" if h else f"{int(m)}:{s:04.1f}"


def pretty(combo):
    return "+".join(p.capitalize() for p in combo.split("+")) if combo else "(none)"


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
        cfg["hotkeys"].update(saved.get("hotkeys", {}))
        for k in ("speed", "loops", "record_moves", "always_on_top", "game_mode", "window_pos"):
            if k in saved:
                cfg[k] = saved[k]
    except Exception:
        pass
    return cfg


# ---------- Windows mouse: real input injection + raw movement (for Roblox and other games) ----------
# Games like Roblox ignore a cursor that just teleports (SetCursorPos, what pynput does), and when
# the camera locks the cursor they only read raw relative movement. SendInput goes through the
# same path as a physical mouse, and Raw Input sees the movement even while the cursor is locked.
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes as W

    _u32, _k32 = ctypes.windll.user32, ctypes.windll.kernel32

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD),
                    ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _KEYBDINPUT(ctypes.Structure):  # only here so the union has Windows' real size
        _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD),
                    ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", W.DWORD), ("u", _INPUTUNION)]

    MOVE, ABSOLUTE, VIRTUALDESK, WHEEL, HWHEEL = 0x1, 0x8000, 0x4000, 0x800, 0x1000
    BTN_FLAGS = {("left", True): 0x2, ("left", False): 0x4, ("right", True): 0x8,
                 ("right", False): 0x10, ("middle", True): 0x20, ("middle", False): 0x40}

    def send_mouse(flags, dx=0, dy=0, data=0):
        inp = _INPUT(0, _INPUTUNION(mi=_MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)))
        _u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))

    def send_move_abs(x, y):
        vx, vy, vw, vh = (_u32.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # virtual desktop
        send_mouse(MOVE | ABSOLUTE | VIRTUALDESK,
                   round((x - vx) * 65535 / max(vw - 1, 1)), round((y - vy) * 65535 / max(vh - 1, 1)))

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

    class _WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                    ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                    ("lpszClassName", W.LPCWSTR)]

    class _RAWINPUTDEVICE(ctypes.Structure):
        _fields_ = [("usUsagePage", W.USHORT), ("usUsage", W.USHORT), ("dwFlags", W.DWORD),
                    ("hwndTarget", W.HWND)]

    class _RAWINPUTHEADER(ctypes.Structure):
        _fields_ = [("dwType", W.DWORD), ("dwSize", W.DWORD), ("hDevice", W.HANDLE), ("wParam", W.WPARAM)]

    class _RAWMOUSE(ctypes.Structure):
        _fields_ = [("usFlags", W.USHORT), ("ulButtons", W.ULONG), ("ulRawButtons", W.ULONG),
                    ("lLastX", W.LONG), ("lLastY", W.LONG), ("ulExtraInformation", W.ULONG)]

    class _RAWINPUT(ctypes.Structure):
        _fields_ = [("header", _RAWINPUTHEADER), ("mouse", _RAWMOUSE)]

    _u32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    _u32.DefWindowProcW.restype = LRESULT
    _u32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
    _u32.CreateWindowExW.restype = W.HWND
    _u32.GetRawInputData.argtypes = [W.HANDLE, W.UINT, W.LPVOID, ctypes.POINTER(W.UINT), W.UINT]
    _k32.GetModuleHandleW.restype = W.HMODULE

    class RawMouse(threading.Thread):
        """Calls on_delta(dx, dy) for every physical mouse movement, even when a game locks the cursor."""

        def __init__(self, on_delta):
            super().__init__(daemon=True)
            self.on_delta, self.tid = on_delta, None

        def wndproc(self, hwnd, msg, wparam, lparam):
            if msg == 0x00FF:  # WM_INPUT
                raw, size = _RAWINPUT(), W.UINT(ctypes.sizeof(_RAWINPUT))
                if _u32.GetRawInputData(lparam, 0x10000003, ctypes.byref(raw), ctypes.byref(size),
                                        ctypes.sizeof(_RAWINPUTHEADER)) != 0xFFFFFFFF \
                        and raw.header.dwType == 0 and not raw.mouse.usFlags & 1 \
                        and (raw.mouse.lLastX or raw.mouse.lLastY):
                    self.on_delta(raw.mouse.lLastX, raw.mouse.lLastY)
            return _u32.DefWindowProcW(hwnd, msg, wparam, lparam)

        def run(self):
            self.tid = _k32.GetCurrentThreadId()
            self._proc = WNDPROC(self.wndproc)  # keep a reference or Windows calls freed memory
            hinst = _k32.GetModuleHandleW(None)
            wc = _WNDCLASSW(lpfnWndProc=self._proc, hInstance=hinst, lpszClassName="TinyRecRaw")
            _u32.RegisterClassW(ctypes.byref(wc))
            hwnd = _u32.CreateWindowExW(0, "TinyRecRaw", "", 0, 0, 0, 0, 0, None, None, hinst, None)
            rid = _RAWINPUTDEVICE(1, 2, 0x100, hwnd)  # generic mouse, RIDEV_INPUTSINK = even when unfocused
            _u32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid))
            msg = W.MSG()
            while _u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _u32.TranslateMessage(ctypes.byref(msg))
                _u32.DispatchMessageW(ctypes.byref(msg))

        def stop(self):
            if self.tid:
                _u32.PostThreadMessageW(self.tid, 0x0012, 0, 0)  # WM_QUIT


# ---------- look ----------
THEME = {"bg": "#1e1f22", "panel": "#2b2d31", "hover": "#383a40", "fg": "#e6e6e6",
         "muted": "#9a9ca3", "dim": "#5c5e66", "accent": "#5865f2", "red": "#ed4245", "green": "#3ba55c"}
FONT = ("Segoe UI", 10)
BOLD = ("Segoe UI", 10, "bold")
SMALL = ("Segoe UI", 9)


def apply_theme(root):
    t = THEME
    root.configure(bg=t["bg"])
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=t["bg"], foreground=t["fg"], font=FONT, bordercolor=t["hover"],
                fieldbackground=t["panel"], troughcolor=t["panel"], lightcolor=t["panel"],
                darkcolor=t["panel"], insertcolor=t["fg"], selectbackground=t["accent"])
    s.configure("Muted.TLabel", foreground=t["muted"])
    s.configure("Head.TLabel", font=BOLD)
    s.configure("Chip.TLabel", background=t["panel"], anchor="center", padding=(8, 4))
    s.map("TCheckbutton", background=[("active", t["bg"])],
          indicatorcolor=[("selected", t["accent"]), ("!selected", t["panel"])])
    s.configure("TCombobox", arrowcolor=t["fg"])
    s.configure("TSpinbox", arrowcolor=t["fg"])
    s.map("TCombobox", fieldbackground=[("readonly", t["panel"])], foreground=[("readonly", t["fg"])])
    s.configure("Horizontal.TProgressbar", background=t["green"], thickness=6)
    root.option_add("*TCombobox*Listbox.background", t["panel"])
    root.option_add("*TCombobox*Listbox.foreground", t["fg"])
    root.option_add("*TCombobox*Listbox.selectBackground", t["accent"])


class Tooltip:
    """Small hint shown when hovering a widget. text can be a function so hotkeys stay current."""

    def __init__(self, widget, text):
        self.w, self.text, self.tip, self.job = widget, text, None, None
        widget.bind("<Enter>", lambda e: self.schedule(), add="+")
        widget.bind("<Leave>", lambda e: self.hide(), add="+")
        widget.bind("<ButtonPress>", lambda e: self.hide(), add="+")

    def schedule(self):
        self.hide()
        self.job = self.w.after(450, self.show)

    def show(self):
        self.job = None
        self.tip = tk.Toplevel(self.w)
        self.tip.overrideredirect(True)
        self.tip.attributes("-topmost", True)
        self.tip.geometry(f"+{self.w.winfo_rootx()}+{self.w.winfo_rooty() + self.w.winfo_height() + 4}")
        tk.Label(self.tip, text=self.text() if callable(self.text) else self.text, font=SMALL,
                 bg=THEME["panel"], fg=THEME["fg"], padx=8, pady=4,
                 highlightthickness=1, highlightbackground=THEME["hover"]).pack()

    def hide(self):
        if self.job:
            self.w.after_cancel(self.job)
            self.job = None
        if self.tip:
            self.tip.destroy()
            self.tip = None


def flat_button(parent, text, command, tip=None, color=None, width=None, bg=None):
    t = THEME
    bg = bg or t["panel"]
    b = tk.Button(parent, text=text, command=command, font=BOLD, width=width, bg=bg,
                  fg=color or t["fg"], activebackground=t["hover"], activeforeground=color or t["fg"],
                  disabledforeground=t["dim"], relief="flat", bd=0, padx=10, pady=5,
                  highlightthickness=0, cursor="hand2")
    b.bind("<Enter>", lambda e: b.config(bg=t["hover"]) if str(b["state"]) != "disabled" else None)
    b.bind("<Leave>", lambda e: b.config(bg=bg))
    if tip:
        Tooltip(b, tip)
    return b


def make_icon(root):
    img = tk.PhotoImage(master=root, width=32, height=32)
    for y in range(32):
        for x in range(32):
            d = ((x - 15.5) ** 2 + (y - 15.5) ** 2) ** 0.5
            if d < 15.5:
                img.put(THEME["red"] if d < 9 else THEME["panel"], (x, y))
    return img


# ---------- app ----------
class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config()
        self.events = []          # [type, time, ...data]
        self.state = "idle"       # idle | recording | playing | capturing
        self.q = queue.Queue()    # listener threads -> UI thread
        self.held = set()         # currently held keys (normalized names)
        self.rec_open = {}        # press id -> indices of presses not yet released
        self.t0 = 0.0
        self.stop_flag = threading.Event()
        self.capture_cb = None
        self.mc = MouseController()
        self.kc = KeyController()
        self.file_path = None

        self.build_ui()
        self.kl = keyboard.Listener(on_press=self.on_press, on_release=self.on_release)
        self.ml = mouse.Listener(on_move=self.on_move, on_click=self.on_click,
                                 on_scroll=self.on_scroll)
        self.kl.start()
        self.ml.start()
        self.raw = RawMouse(self.on_raw) if sys.platform == "win32" else None
        if self.raw:
            self.raw.start()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(30, self.pump)

        if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
            self.load_file(sys.argv[1])

    # ----- UI -----
    def build_ui(self):
        r, t = self.root, THEME
        apply_theme(r)
        r.title("TinyRec")
        r.resizable(False, False)
        r.attributes("-topmost", self.cfg["always_on_top"])
        self.icon = make_icon(r)  # keep a reference or Tk drops the image
        r.iconphoto(True, self.icon)
        if self.cfg.get("window_pos"):
            # shortcut: no off-screen check, delete window_pos from the config if the window vanishes
            r.geometry(self.cfg["window_pos"])
        hk = lambda a: pretty(self.cfg["hotkeys"].get(a, ""))

        bar = ttk.Frame(r, padding=(8, 8, 8, 6))
        bar.pack(fill="x")
        self.btn_open = flat_button(bar, "Open", self.open_file, "Open a macro  (.trec  .txt  .rec  .json)")
        self.btn_save = flat_button(bar, "Save", self.save_file, "Save this macro")
        self.btn_rec = flat_button(bar, "●  Rec", self.toggle_record,
                                   lambda: f"Record / stop    {hk('record')}", t["red"], 7)
        self.btn_play = flat_button(bar, "▶  Play", self.toggle_play,
                                    lambda: f"Play / stop    {hk('play')}", t["green"], 7)
        self.btn_set = flat_button(bar, "⚙", self.open_settings, "Settings and hotkeys")
        for b in (self.btn_open, self.btn_save, self.btn_rec, self.btn_play, self.btn_set):
            b.pack(side="left", padx=2)

        opts = ttk.Frame(r, padding=(12, 0, 12, 8))
        opts.pack(fill="x")
        ttk.Label(opts, text="Speed", style="Muted.TLabel").pack(side="left")
        self.speed_var = tk.StringVar(value=f"{self.cfg['speed']:g}")
        ttk.Combobox(opts, textvariable=self.speed_var, width=5,
                     values=["0.25", "0.5", "1", "2", "4", "8", "16", "100"]).pack(side="left", padx=(6, 2))
        ttk.Label(opts, text="×", style="Muted.TLabel").pack(side="left", padx=(0, 16))
        ttk.Label(opts, text="Loops", style="Muted.TLabel").pack(side="left")
        self.loops_var = tk.StringVar(value=str(self.cfg["loops"]))
        ttk.Spinbox(opts, from_=0, to=100000, textvariable=self.loops_var, width=6).pack(side="left", padx=6)
        ttk.Label(opts, text="0 = forever", style="Muted.TLabel").pack(side="left")

        panel = tk.Frame(r, bg=t["panel"])
        panel.pack(fill="x", padx=10, pady=(0, 10))
        head = tk.Frame(panel, bg=t["panel"])
        head.pack(fill="x", padx=10, pady=(8, 4))
        self.dot = tk.Label(head, text="●", bg=t["panel"], fg=t["muted"], font=FONT)
        self.dot.pack(side="left")
        self.state_var, self.time_var, self.status = tk.StringVar(), tk.StringVar(), tk.StringVar()
        tk.Label(head, textvariable=self.state_var, bg=t["panel"], fg=t["fg"], font=BOLD).pack(side="left", padx=(4, 0))
        tk.Label(head, textvariable=self.time_var, bg=t["panel"], fg=t["muted"], font=FONT).pack(side="right")
        self.progress = ttk.Progressbar(panel, mode="determinate", maximum=1.0)
        self.progress.pack(fill="x", padx=10)
        tk.Label(panel, textvariable=self.status, bg=t["panel"], fg=t["muted"], font=SMALL,
                 anchor="w").pack(fill="x", padx=10, pady=(4, 8))
        self.loop_n, self.loop_start = 0, None
        self.set_status()
        self.tick()

    def set_status(self, text=None):
        """Bottom line: a message, or the current macro's name, size and length."""
        name = os.path.basename(self.file_path) if self.file_path else None
        self.root.title(f"TinyRec — {name}" if name else "TinyRec")
        if text is None:
            if not self.events:
                text = "No macro yet. Press Rec to record one."
            else:
                text = f"{name or 'Unsaved recording'}   ·   {len(self.events)} events   ·   {macro_length(self.events)}"
        self.status.set(text)

    def tick(self):
        """Live header: what's happening, a timer, and playback progress."""
        t, now = THEME, time.perf_counter()
        if self.state == "recording":
            self.dot.config(fg=t["red"] if int(now * 2) % 2 == 0 else t["panel"])  # blink
            self.state_var.set("Recording")
            self.time_var.set(fmt_secs(now - self.t0))
            self.progress["value"] = 0
        elif self.state == "playing" and self.loop_start is not None:
            done = min((now - self.loop_start) * self.play_speed, self.play_len)
            self.dot.config(fg=t["green"])
            loops = f" of {self.play_loops}" if self.play_loops else ""
            self.state_var.set(f"Playing   loop {self.loop_n + 1}{loops}")
            self.time_var.set(f"{fmt_secs((self.play_len - done) / self.play_speed)} left")
            self.progress["value"] = done / self.play_len if self.play_len else 1
        elif self.state == "capturing":
            self.dot.config(fg=t["accent"])
            self.state_var.set("Press the new hotkey…")
            self.time_var.set("")
        else:
            self.dot.config(fg=t["muted"])
            self.state_var.set("Ready")
            self.time_var.set(macro_length(self.events) if self.events else "")
            self.progress["value"] = 0
        self.root.after(100, self.tick)

    def refresh_buttons(self):
        rec, play = self.state == "recording", self.state == "playing"
        self.btn_rec.config(text="■  Stop" if rec else "●  Rec", state="disabled" if play else "normal")
        self.btn_play.config(text="■  Stop" if play else "▶  Play", state="disabled" if rec else "normal")
        for b in (self.btn_open, self.btn_save, self.btn_set):
            b.config(state="normal" if self.state == "idle" else "disabled")
        for b in (self.btn_open, self.btn_save, self.btn_rec, self.btn_play, self.btn_set):
            b.config(bg=THEME["panel"])

    # ----- listener callbacks (background threads) -----
    def combo(self, main):
        return "+".join([m for m in MOD_ORDER if m in self.held] + [main])

    def on_press(self, key):
        name = key_name(key)
        if name not in MOD_ORDER:
            combo = self.combo(name)
            if self.state == "capturing":
                self.held.add(name)
                self.q.put(("captured", combo))
                return
            for action, hk in self.cfg["hotkeys"].items():
                if hk and combo == hk:
                    self.held.add(name)
                    self.q.put(("hotkey", action))
                    return  # hotkey presses are never recorded
        self.held.add(name)
        if self.state == "recording":
            self.add_press("k" + json.dumps(key_to_data(key)), "key", key_to_data(key), True)

    def on_release(self, key):
        self.held.discard(key_name(key))
        if self.state == "recording":
            self.add_release("k" + json.dumps(key_to_data(key)), "key", key_to_data(key), False)

    def on_move(self, x, y):
        if self.state == "recording" and self.cfg["record_moves"] and not self.cfg["game_mode"]:
            self.add("move", x, y)

    def on_raw(self, dx, dy):
        if self.state == "recording" and self.cfg["record_moves"] and self.cfg["game_mode"]:
            self.add("rel", dx, dy)

    def on_click(self, x, y, button, pressed):
        if self.state == "recording":
            pid = "m" + button.name
            if pressed:
                self.add_press(pid, "click", x, y, button.name, True)
            else:
                self.add_release(pid, "click", x, y, button.name, False)

    def on_scroll(self, x, y, dx, dy):
        if self.state == "recording":
            self.add("scroll", x, y, dx, dy)

    def add(self, typ, *data):
        self.events.append([typ, round(time.perf_counter() - self.t0, 4), *data])

    def add_press(self, pid, typ, *data):
        self.rec_open.setdefault(pid, []).append(len(self.events))
        self.add(typ, *data)

    def add_release(self, pid, typ, *data):
        # Only record releases whose press we saw (skips the click/keys that started recording).
        if self.rec_open.pop(pid, None) is not None:
            self.add(typ, *data)

    # ----- UI-thread message pump -----
    def pump(self):
        try:
            while True:
                msg, val = self.q.get_nowait()
                if msg == "hotkey":
                    if val == "record":
                        self.toggle_record()
                    elif val == "play":
                        self.toggle_play()
                    elif val == "stop":
                        self.stop_all()
                elif msg == "captured" and self.state == "capturing":
                    self.state = "idle"
                    cb, self.capture_cb = self.capture_cb, None
                    if cb:
                        cb(val)
                elif msg == "loopstart":
                    self.loop_n, self.loop_start = val
                elif msg == "done":
                    self.state = "idle"
                    self.refresh_buttons()
                    self.set_status()
        except queue.Empty:
            pass
        self.root.after(30, self.pump)

    # ----- record -----
    def toggle_record(self):
        if self.state == "idle":
            self.events, self.rec_open = [], {}
            self.t0 = time.perf_counter()
            if self.cfg["game_mode"]:  # rel moves are relative, so remember where the cursor started
                self.events.append(["move", 0.0, *self.mc.position])
            self.state = "recording"
            self.set_status("Press " + pretty(self.cfg["hotkeys"]["record"]) + " to stop recording")
        elif self.state == "recording":
            self.state = "idle"
            # Drop presses that were never released (e.g. the stop hotkey's Ctrl/Shift/Alt,
            # or the click on the Stop button) so playback doesn't leave keys stuck down.
            dead = sorted((i for idxs in self.rec_open.values() for i in idxs), reverse=True)
            for i in dead:
                del self.events[i]
            self.rec_open = {}
            self.set_status()
        self.refresh_buttons()

    # ----- play -----
    def toggle_play(self):
        if self.state == "playing":
            self.stop_flag.set()
            return
        if self.state != "idle":
            return
        if not self.events:
            self.set_status("Nothing recorded yet")
            return
        try:
            speed = max(0.01, float(self.speed_var.get()))
            loops = max(0, int(float(self.loops_var.get())))
        except ValueError:
            messagebox.showerror("TinyRec", "Speed and loops must be numbers.")
            return
        self.cfg["speed"], self.cfg["loops"] = speed, loops
        self.stop_flag.clear()
        self.play_len, self.play_speed, self.play_loops = macro_seconds(self.events), speed, loops
        self.loop_n, self.loop_start = 0, None
        self.state = "playing"
        self.refresh_buttons()
        self.set_status("Press " + pretty(self.cfg["hotkeys"]["play"]) + " to stop playing")
        threading.Thread(target=self.play_worker, args=(list(self.events), speed, loops),
                         daemon=True).start()

    def play_worker(self, events, speed, loops):
        down = {}  # id -> object to release on exit
        n = 0
        game = any(ev[0] == "rel" for ev in events)
        try:
            while not self.stop_flag.is_set() and (loops == 0 or n < loops):
                start = time.perf_counter()
                self.q.put(("loopstart", (n, start)))
                for ev in events:
                    target = start + ev[1] / speed
                    while True:
                        if self.stop_flag.is_set():
                            return
                        rem = target - time.perf_counter()
                        if rem <= 0:
                            break
                        time.sleep(min(rem, 0.01))
                    self.do_event(ev, down, game)
                n += 1
        finally:
            for pid, obj in down.items():
                try:
                    if pid.startswith("m"):
                        if sys.platform == "win32":
                            send_mouse(BTN_FLAGS[(obj.name, False)])
                        else:
                            self.mc.release(obj)
                    else:
                        self.kc.release(obj)
                except Exception:
                    pass
            self.q.put(("done", None))

    def do_event(self, ev, down, game):
        typ, win = ev[0], sys.platform == "win32"
        try:
            if typ == "move":
                send_move_abs(ev[2], ev[3]) if win else setattr(self.mc, "position", (ev[2], ev[3]))
            elif typ == "rel":
                send_mouse(MOVE, ev[2], ev[3]) if win else self.mc.move(ev[2], ev[3])
            elif typ == "click":
                if not game:  # in game mode the rel moves already put the cursor (or camera) there
                    send_move_abs(ev[2], ev[3]) if win else setattr(self.mc, "position", (ev[2], ev[3]))
                btn, pid = Button[ev[4]], "m" + ev[4]
                if win:
                    send_mouse(BTN_FLAGS[(ev[4], ev[5])])
                else:
                    (self.mc.press if ev[5] else self.mc.release)(btn)
                if ev[5]:
                    down[pid] = btn
                else:
                    down.pop(pid, None)
            elif typ == "scroll":
                if not game:
                    send_move_abs(ev[2], ev[3]) if win else setattr(self.mc, "position", (ev[2], ev[3]))
                if win:
                    if ev[5]:
                        send_mouse(WHEEL, data=ev[5] * 120)
                    if ev[4]:
                        send_mouse(HWHEEL, data=ev[4] * 120)
                else:
                    self.mc.scroll(ev[4], ev[5])
            elif typ == "key":
                k, pid = data_to_key(ev[2]), "k" + json.dumps(ev[2])
                if ev[3]:
                    self.kc.press(k)
                    down[pid] = k
                else:
                    self.kc.release(k)
                    down.pop(pid, None)
        except Exception:
            pass  # skip anything the OS refuses

    def stop_all(self):
        if self.state == "recording":
            self.toggle_record()
        elif self.state == "playing":
            self.stop_flag.set()

    # ----- files -----
    def save_file(self):
        if not self.events:
            self.set_status("Nothing to save")
            return
        path = filedialog.asksaveasfilename(defaultextension=".trec",
                                            initialfile=os.path.basename(self.file_path or "macro.trec"),
                                            filetypes=FILE_TYPES)
        if not path:
            return
        ext, note = os.path.splitext(path)[1].lower(), ""
        if ext == ".rec":
            data, skipped = write_rec(self.events)
            if skipped:
                note = f" ({skipped} scroll/typed/game-mode events can't go in .rec — use .trec to keep them)"
        elif ext == ".txt":
            data = write_script(self.events).encode("utf-8")
        elif ext == ".json":
            data = json.dumps({"app": "TinyRec", "version": 1, "events": self.events}).encode("utf-8")
        else:
            data = write_trec(self.events)
        try:
            with open(path, "wb") as f:
                f.write(data)
        except OSError as e:
            messagebox.showerror("TinyRec", f"Couldn't save:\n{e}")
            return
        self.file_path = path
        self.set_status(f"Saved {os.path.basename(path)}{note}")

    def open_file(self):
        path = filedialog.askopenfilename(filetypes=FILE_TYPES)
        if path:
            self.load_file(path)

    def load_file(self, path):
        try:
            with open(path, "rb") as f:
                data = f.read()
            ext = os.path.splitext(path)[1].lower()
            if ext == ".rec":
                events = read_rec(data)
            elif ext == ".txt":
                events = read_script(data.decode("utf-8-sig"))
            elif ext == ".json":
                events = json.loads(data)["events"]
            else:
                events, screen = read_trec(data)
                here = screen_info()
                if screen and here and list(screen) != here and messagebox.askyesno(
                        "TinyRec", f"This macro was recorded on a {screen[0]}x{screen[1]} screen, "
                                   f"yours is {here[0]}x{here[1]}.\n\nScale the clicks to fit your screen?"):
                    rescale(events, here[0] / screen[0], here[1] / screen[1])
            self.events = events
            self.file_path = path
            self.set_status(f"Loaded {os.path.basename(path)} ({macro_length(self.events)} long)")
        except Exception as e:
            messagebox.showerror("TinyRec", f"Couldn't open that file:\n{e}")

    # ----- settings -----
    def open_settings(self):
        if self.state != "idle":
            return
        t = THEME
        win = tk.Toplevel(self.root, bg=t["bg"])
        win.title("TinyRec settings")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.transient(self.root)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both")

        ttk.Label(body, text="Hotkeys", style="Head.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(body, text="Click Change, then press the key combo you want.",
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 6))
        self.hk_vars = {}
        for row, (action, label) in enumerate(ACTION_LABELS.items(), start=2):
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 12))
            var = tk.StringVar(value=pretty(self.cfg["hotkeys"].get(action, "")))
            self.hk_vars[action] = var
            ttk.Label(body, textvariable=var, width=20, style="Chip.TLabel", anchor="center").grid(row=row, column=1, padx=4)
            flat_button(body, "Change", lambda a=action: self.capture(a)).grid(row=row, column=2, padx=2)
            flat_button(body, "Clear", lambda a=action: self.set_hotkey(a, ""),
                        color=t["muted"]).grid(row=row, column=3, padx=(2, 0))

        moves = tk.BooleanVar(value=self.cfg["record_moves"])
        game = tk.BooleanVar(value=self.cfg["game_mode"])
        top = tk.BooleanVar(value=self.cfg["always_on_top"])

        def apply_opts():
            self.cfg["record_moves"] = moves.get()
            self.cfg["game_mode"] = game.get()
            self.cfg["always_on_top"] = top.get()
            self.root.attributes("-topmost", top.get())
            self.save_config()

        ttk.Label(body, text="Recording", style="Head.TLabel").grid(row=6, column=0, sticky="w", pady=(14, 4))
        ttk.Checkbutton(body, text="Record mouse movement (off = clicks only)", variable=moves,
                        command=apply_opts).grid(row=7, column=0, columnspan=4, sticky="w")
        ttk.Checkbutton(body, text="Game mode: raw mouse movement for Roblox camera / first-person",
                        variable=game, command=apply_opts).grid(row=8, column=0, columnspan=4, sticky="w")
        ttk.Label(body, text="Window", style="Head.TLabel").grid(row=9, column=0, sticky="w", pady=(14, 4))
        ttk.Checkbutton(body, text="Keep TinyRec on top of other windows", variable=top,
                        command=apply_opts).grid(row=10, column=0, columnspan=4, sticky="w")

        foot = ttk.Frame(body)
        foot.grid(row=11, column=0, columnspan=4, sticky="ew", pady=(16, 0))
        flat_button(foot, "Reset hotkeys", self.reset_hotkeys, color=t["muted"]).pack(side="left")
        flat_button(foot, "Done", lambda: on_close(), bg=t["accent"]).pack(side="right")

        def on_close():
            if self.state == "capturing":
                self.state, self.capture_cb = "idle", None
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", on_close)

    def capture(self, action):
        if self.state not in ("idle", "capturing"):
            return
        self.hk_vars[action].set("press a key combo…")
        self.state = "capturing"
        self.capture_cb = lambda combo: self.set_hotkey(action, combo)

    def set_hotkey(self, action, combo):
        hks = self.cfg["hotkeys"]
        for other, hk in hks.items():  # one combo can only do one thing
            if other != action and hk == combo and combo:
                hks[other] = ""
        hks[action] = combo
        for a, var in getattr(self, "hk_vars", {}).items():
            var.set(pretty(hks.get(a, "")))
        self.save_config()
        self.set_status()

    def reset_hotkeys(self):
        self.cfg["hotkeys"] = dict(DEFAULT_CONFIG["hotkeys"])
        for a, var in self.hk_vars.items():
            var.set(pretty(self.cfg["hotkeys"][a]))
        self.save_config()
        self.set_status()

    def save_config(self):
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, indent=2)
        except Exception:
            pass

    def quit(self):
        self.stop_flag.set()
        try:
            self.cfg["speed"] = float(self.speed_var.get())
            self.cfg["loops"] = int(float(self.loops_var.get()))
        except ValueError:
            pass
        self.cfg["window_pos"] = f"+{self.root.winfo_x()}+{self.root.winfo_y()}"
        self.save_config()
        self.kl.stop()
        self.ml.stop()
        if self.raw:
            self.raw.stop()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
