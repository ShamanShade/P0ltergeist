"""The few things that need Windows itself: starting with the PC, power, and coming back to the front."""
import ctypes
import subprocess
import sys

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def command(script):
    """What Windows should run to open P0ltergeist: the installed .exe, or Python with the script."""
    return f'"{sys.executable}"' if getattr(sys, "frozen", False) else f'"{sys.executable}" "{script}"'


def starts_with_windows():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as key:
            return bool(winreg.QueryValueEx(key, "P0ltergeist")[0])
    except (ImportError, OSError):
        return False


def start_with_windows(on, script):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
        if on:
            winreg.SetValueEx(key, "P0ltergeist", 0, winreg.REG_SZ, command(script))
        else:
            try:
                winreg.DeleteValue(key, "P0ltergeist")
            except FileNotFoundError:
                pass


def power(what):
    if what == "Sleep":
        ctypes.windll.powrprof.SetSuspendState(0, 0, 0)
    else:
        subprocess.Popen(["shutdown", {"Restart": "/r", "Shut down": "/s"}[what], "/t", "0"])


def bring_to_front(window_id):
    if sys.platform == "win32":
        user32 = ctypes.windll.user32
        user32.keybd_event(0x12, 0, 0, 0)               # Windows only lets a program come forward after a key press
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(ctypes.c_void_p(window_id))
