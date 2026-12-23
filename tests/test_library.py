"""python tests/test_library.py"""
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import library as lib

with tempfile.TemporaryDirectory() as d:
    d = Path(d)

    def put(path, text=""):
        path = d / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
        return path

    def acf(id, name, flags):
        return f'"AppState"\n{{\n "appid" "{id}"\n "name" "{name}"\n "StateFlags" "{flags}"\n}}'

    # Steam: two library folders, one half-installed game, Steam's own shared files
    put("steam/steamapps/libraryfolders.vdf", f'"0" {{ "path" "{d / "steam"}" }} "1" {{ "path" "{d / "second"}" }}')
    put("steam/steamapps/appmanifest_10.acf", acf(10, "Game: One", 4))
    put("steam/steamapps/appmanifest_11.acf", acf(11, "Downloading", 1026))
    put("steam/steamapps/appmanifest_228980.acf", acf(228980, "Steamworks Common Redistributables", 4))
    put("second/steamapps/appmanifest_12.acf", acf(12, "Game Two", 6))
    art = put("steam/appcache/librarycache/10/abc/library_header.jpg")
    put("steam/appcache/librarycache/10/abc/library_hero.jpg")
    put("steam/userdata/1/config/localconfig.vdf", """"apps" { "10" { "LastPlayed" "1700000000" "Playtime" "90"
        "cloud" { "x" "1" } } "12" { "Playtime" "5" } } "friends" { "77" { "name" "someone" } }""")
    put("steam/userdata/2/config/localconfig.vdf", '"apps" { "10" { "LastPlayed" "1600000000" "Playtime" "10" } }')
    games = {g["name"]: g for g in lib.steam(d / "steam")}
    assert set(games) == {"Game: One", "Game Two"}, games
    assert games["Game: One"]["target"] == "steam://rungameid/10" and games["Game: One"]["art"] == str(art)
    one = games["Game: One"]
    assert (one["played"], one["last"]) == (100, 1700000000) and one["hero"].endswith("library_hero.jpg")
    assert games["Game Two"]["played"] == 5 and games["Game Two"]["art"] is None
    assert lib.steam(None) == [] and lib.steam(d / "nowhere") == []

    # Epic: a game, its add-on, a non-game and a broken file
    game = {"AppName": "Abc", "DisplayName": "Epic One", "CatalogNamespace": "ns", "CatalogItemId": "it",
            "AppCategories": ["public", "games"], "MainGameAppName": "Abc"}
    put("epic/a.item", json.dumps(game))
    put("epic/b.item", json.dumps({**game, "AppName": "Dlc"}))
    put("epic/c.item", json.dumps({**game, "AppName": "UE", "MainGameAppName": "UE", "AppCategories": ["engines"]}))
    put("epic/d.item", "{oops")
    (one,) = lib.epic(d / "epic")
    assert one["target"] == "com.epicgames.launcher://apps/ns%3Ait%3AAbc?action=launch&silent=true"

    # Modrinth: new database, old database, none
    for folder, table in (("new", "instances (id TEXT, name TEXT, icon_path TEXT, submitted_time_played INT, recent_time_played INT, last_played INT)"), ("old", "profiles (path TEXT, name TEXT)")):
        (d / folder).mkdir()
        con = sqlite3.connect(d / folder / "app.db")
        con.execute(f"CREATE TABLE {table}")
        con.execute(f"INSERT INTO {table.split()[0]} VALUES ('a b/1', 'My Pack'{', NULL, 3600, 600, NULL' * (folder == 'new')})")
        con.commit()
        con.close()
    (pack,) = lib.modrinth(d / "new")
    assert pack["name"] == "My Pack" and pack["target"] == "modrinth://launch/instance/a%20b%2F1"
    assert pack["played"] == 70 and pack["last"] == 0
    assert lib.modrinth(d / "old") == [] and lib.modrinth(d / "nowhere") == []

    # GOG: a game, its add-on, and one whose program is gone
    exe = str(put("gog/one.exe"))
    (one,) = lib.gog([{"gameID": "1", "gameName": "Gog One", "exe": exe}, {"gameName": "no id", "exe": exe},
                      {"gameID": "2", "gameName": "Add-on", "exe": exe, "dependsOn": "1"},
                      {"gameID": "3", "gameName": "Gone", "exe": str(d / "gone.exe")}])
    assert one["name"] == "Gog One" and one["target"] == exe

    # Xbox: Microsoft's own publisher name must give the well-known 8wekyb3d8bbwe
    microsoft = "CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US"
    put("XboxGames/Some Game/Content/MicrosoftGame.config", f"""<?xml version="1.0" encoding="utf-8"?><Game>
        <Identity Name="Microsoft.SomeGame" Publisher="{microsoft}"/><ExecutableList><Executable Name="a.exe" Id="Main"/>
        </ExecutableList><ShellVisuals Square480x480Logo="logo.png"/></Game>""")
    put("XboxGames/Some Game/Content/logo.png")
    put("XboxGames/Broken/Content/MicrosoftGame.config", "<Game>")
    (one,) = lib.xbox([d / "XboxGames", d / "nowhere"])
    assert one["target"] == "shell:AppsFolder\\Microsoft.SomeGame_8wekyb3d8bbwe!Main" and one["name"] == "Some Game"
    assert one["art"].endswith("logo.png")

    # Start menu: programs yes, uninstallers and Windows' own tools no, duplicates once
    for name in ("Blender/Blender 5.lnk", "Roblox/Roblox Player.lnk", "App/Uninstall App.lnk", "Windows Tools/x.lnk"):
        put("menu/" + name)
    put("menu2/blender 5.lnk")
    menu = {i["name"]: i["group"] for i in lib.start_menu([d / "menu", d / "menu2", d / "nowhere"])}
    assert menu == {"Blender 5": "Software", "Roblox Player": "Roblox"}, menu

    # your own folders
    for name in ("Tool.exe", "app/Run.bat", "app/venv/python.exe", "app/unins000.exe", "app/notes.txt",
                 "a/b/c/Deep.exe", "a/b/c/d/TooDeep.exe"):
        put("mine/" + name)
    assert [Path(p).name for p in lib.find_programs(d / "mine")] == ["Deep.exe", "Run.bat", "Tool.exe"]
    assert len(lib.custom([str(d / "mine/Tool.exe"), str(d / "gone.exe")])) == 1

for text, want in {"123": "123", "https://www.roblox.com/games/456/My-Game-2": "456", "roblox://placeId=789&x=1": "789",
                   "https://www.roblox.com/games/start?placeId=42": "42", "hello": None, "": None}.items():
    assert lib.place_id(text) == want, text
assert lib.user_id("https://www.roblox.com/users/156/profile") == "156" and lib.user_id(" 7 ") == "7"
assert lib.user_id("roblox.com/games/5") is None and lib.user_id("") is None
print("library tests pass")
