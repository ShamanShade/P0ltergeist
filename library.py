"""Finds what's installed on this PC. Every finder returns a list of items (see item())."""
import hashlib
import json
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

JUNK = re.compile(r"\b(uninstall\w*|unins\d*|readme|read me|release notes|help|manual|documentation|website|"
                  r"license|setup|install\w*|updater?|crash\w*|redist\w*|vc_?redist\S*|gradlew?|gradle-wrapper)\b", re.I)
WINDOWS_FOLDERS = {"accessibility", "accessories", "administrative tools", "startup", "system tools",
                   "windows powershell", "windows tools", "maintenance"}
SKIP_FOLDERS = {"node_modules", "venv", ".venv", "env", "__pycache__", "site-packages", "$recycle.bin"}
PROGRAMS = {".exe", ".bat", ".cmd", ".pyw", ".jar"}


def item(id, name, group, source, target, art=None, hero=None, played=0, last=0):
    """target is what Windows opens: a program, a shortcut or a link such as steam://...
    art goes on the tile and hero behind the title. played is in minutes, last is when it was last played."""
    return {"id": id, "name": name, "group": group, "source": source, "target": target, "art": art, "hero": hero,
            "played": played, "last": last}


def steam_folder():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            return Path(winreg.QueryValueEx(key, "SteamPath")[0])
    except (ImportError, OSError):
        return None


def steam_times(root):
    """{app id: (minutes played, last played)} from every Steam account used on this PC."""
    times = {}
    for path in root.glob("userdata/*/config/localconfig.vdf"):
        try:
            text = path.read_text("utf-8", "replace")
        except OSError:
            continue
        for app, body in re.findall(r'"(\d+)"\s*\{([^{}]*)', text):
            info = dict(re.findall(r'"(LastPlayed|Playtime)"\s+"(\d+)"', body))
            if info:
                old = times.get(app, (0, 0))
                times[app] = (old[0] + int(info.get("Playtime", 0)), max(old[1], int(info.get("LastPlayed", 0))))
    return times


def steam(root):
    if not root:
        return []
    cache, times = root / "appcache" / "librarycache", steam_times(root)
    apps = root / "steamapps"
    try:
        listed = re.findall(r'"path"\s+"([^"]+)"', (apps / "libraryfolders.vdf").read_text("utf-8", "replace"))
    except OSError:
        listed = []
    folders = {os.path.normcase(p): p for p in [apps, *(Path(p.replace("\\\\", "\\")) / "steamapps" for p in listed)]}
    found = {}
    for folder in folders.values():
        for manifest in folder.glob("appmanifest_*.acf"):
            try:
                text = manifest.read_text("utf-8", "replace")
            except OSError:
                continue
            info = dict(re.findall(r'"(appid|name|StateFlags)"\s+"([^"]*)"', text))
            app = info.get("appid", "")
            # StateFlags 4 = fully installed; 228980 is Steam's shared files, not a game
            if not app.isdigit() or not int(info.get("StateFlags") or 0) & 4 or app == "228980":
                continue
            art, hero = (next((p for look in (f"{app}/**/{name}.jpg", f"{app}_{name}.jpg", f"{app}/**/library_{name}.jpg")
                               for p in cache.glob(look)), None) for name in ("header", "library_hero"))
            played, last = times.get(app, (0, 0))
            found[app] = item(f"steam:{app}", info.get("name") or app, "Games", "Steam",
                              f"steam://rungameid/{app}", art and str(art), hero and str(hero), played, last)
    return list(found.values())


def epic(manifests):
    found = []
    for path in manifests.glob("*.item"):
        try:
            m = json.loads(path.read_text("utf-8", "replace"))
            app = m["AppName"]
            if "games" not in m.get("AppCategories", []) or m.get("bIsIncompleteInstall") \
                    or m.get("MainGameAppName", app) not in ("", app):          # an add-on for another game
                continue
            link = quote(f"{m['CatalogNamespace']}:{m['CatalogItemId']}:{app}", safe="")
            found.append(item(f"epic:{app}", m["DisplayName"], "Games", "Epic Games",
                              f"com.epicgames.launcher://apps/{link}?action=launch&silent=true"))
        except (OSError, ValueError, KeyError):
            continue
    return found


def gog_registry():
    """What GOG wrote down about each game: [{"gameID": ..., "gameName": ..., "exe": ...}]."""
    rows = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\GOG.com\Games") as games:
            for i in range(winreg.QueryInfoKey(games)[0]):
                with winreg.OpenKey(games, winreg.EnumKey(games, i)) as key:
                    rows.append({name: value for name, value, _ in
                                 (winreg.EnumValue(key, n) for n in range(winreg.QueryInfoKey(key)[1]))})
    except (ImportError, OSError):
        pass
    return rows


def gog(rows):
    return [item(f"gog:{r['gameID']}", r["gameName"], "Games", "GOG", r["exe"]) for r in rows
            if r.get("gameID") and r.get("gameName") and not r.get("dependsOn") and os.path.isfile(r.get("exe") or "")]


def package_family(name, publisher):
    """The name Windows gives an Xbox app's package: its name plus a short hash of its publisher."""
    bits = "".join(f"{b:08b}" for b in hashlib.sha256(publisher.encode("utf-16-le")).digest()[:8]) + "0"
    letters = "0123456789abcdefghjkmnpqrstvwxyz"
    return name + "_" + "".join(letters[int(bits[i:i + 5], 2)] for i in range(0, 65, 5))


def xbox(folders):
    # shortcut: only looks in <drive>/XboxGames, read each drive's .GamingRoot file if someone renamed that folder
    found = []
    for folder in folders:
        for path in folder.glob("*/Content/MicrosoftGame.config"):
            try:
                game = ET.fromstring(path.read_bytes())
                who = game.find("Identity")
                family = package_family(who.attrib["Name"], who.attrib["Publisher"])
                app = next(e.get("Id") or "Game" for e in game.iter("Executable"))
            except (OSError, ET.ParseError, AttributeError, KeyError, StopIteration):
                continue
            looks = game.find("ShellVisuals")
            logo = path.parent / ((looks is not None and looks.get("Square480x480Logo")) or "none")
            found.append(item(f"xbox:{family}", path.parent.parent.name, "Games", "Xbox",
                              f"shell:AppsFolder\\{family}!{app}", str(logo) if logo.is_file() else None))
    return found


def modrinth(folder):
    db = folder / "app.db"
    if not db.is_file():
        return []
    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
            rows = con.execute("SELECT id, name, icon_path, submitted_time_played + recent_time_played, last_played "
                               "FROM instances").fetchall()
    except sqlite3.Error:       # an older Modrinth App, which can't start an instance from a link
        return []
    return [item(f"modrinth:{id}", name, "Modrinth", "Modrinth instance",
                 "modrinth://launch/instance/" + quote(id, safe=""), icon if icon and os.path.isfile(icon) else None,
                 played=(seconds or 0) // 60, last=last or 0) for id, name, icon, seconds, last in rows]


def start_menu(folders):
    found = {}
    for folder in folders:
        for path in sorted(folder.rglob("*.lnk")):
            inside = {p.lower() for p in path.relative_to(folder).parts[:-1]}
            name = path.stem
            if inside & WINDOWS_FOLDERS or JUNK.search(name):
                continue
            group = next((g for g in ("Roblox", "Modrinth") if name.startswith(g)), "Software")
            found.setdefault(name.lower(), item(f"start:{name.lower()}", name, group,
                                                "Windows program" if group == "Software" else group, str(path)))
    return list(found.values())


def find_programs(folder, depth=4):
    """Programs inside a folder of your own software."""
    # shortcut: looks 4 folders deep, raise depth if someone keeps programs deeper than that
    found = []
    top = len(Path(folder).parts)
    for here, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_FOLDERS and not d.startswith(".")
                   and len(Path(here).parts) - top < depth - 1]
        found += [os.path.join(here, f) for f in files
                  if os.path.splitext(f)[1].lower() in PROGRAMS and not JUNK.search(os.path.splitext(f)[0])]
    return sorted(found, key=str.lower)


def custom(paths):
    return [item(f"custom:{p}", Path(p).stem, "Custom", "Custom software", p) for p in paths if os.path.isfile(p)]


def place_id(text):
    """The place ID in a Roblox game link, or a bare ID. None if there isn't one."""
    m = re.fullmatch(r"\d+", text.strip()) or re.search(r"(?:placeId=|/games/)(\d+)", text, re.I)
    return re.search(r"\d+$", m[0])[0] if m else None


def user_id(text):
    """The user ID in a Roblox profile link, or a bare ID. None if there isn't one."""
    m = re.fullmatch(r"\s*(\d+)\s*", text) or re.search(r"/users/(\d+)", text)
    return m[1] if m else None


def experiences(pinned):
    return [item(f"roblox:{id}", name, "Roblox", "Roblox experience", f"roblox://placeId={id}")
            for id, name in pinned.items()]


def scan(config):
    env = {k: Path(os.environ.get(k) or "missing") for k in ("APPDATA", "PROGRAMDATA")}
    menu = Path("Microsoft/Windows/Start Menu/Programs")
    found = (custom(config["custom"]) + experiences(config["experiences"]) + steam(steam_folder())
             + epic(env["PROGRAMDATA"] / "Epic/EpicGamesLauncher/Data/Manifests")
             + gog(gog_registry()) + xbox([Path(f"{d}:/XboxGames") for d in "CDEFGHIJKLMNOPQRSTUVWXYZ"])
             + modrinth(env["APPDATA"] / "ModrinthApp"))
    names = {i["name"].lower() for i in found}
    return found + [i for i in start_menu([env["APPDATA"] / menu, env["PROGRAMDATA"] / menu])
                    if i["name"].lower() not in names]
