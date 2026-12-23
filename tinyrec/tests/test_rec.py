import sys, types, struct, enum
# stub pynput so the module imports without a display
class Key(enum.Enum):
    shift = types.SimpleNamespace(vk=0xA0)
    left = types.SimpleNamespace(vk=0x25)
    enter = types.SimpleNamespace(vk=0x0D)
pk = types.ModuleType("pynput.keyboard"); pk.Key = Key; pk.KeyCode = object; pk.Controller = object; pk.Listener = object
pm = types.ModuleType("pynput.mouse"); pm.Button = object; pm.Controller = object; pm.Listener = object
p = types.ModuleType("pynput"); p.keyboard, p.mouse = pk, pm
sys.modules.update({"pynput": p, "pynput.keyboard": pk, "pynput.mouse": pm})
for m in ("tkinter","tkinter.ttk","tkinter.filedialog","tkinter.messagebox"): sys.modules.setdefault(m, types.ModuleType(m))
sys.modules["tkinter"].ttk=sys.modules["tkinter"].filedialog=sys.modules["tkinter"].messagebox=None
sys.path.insert(0, sys.argv[1])
import tinyrec as t

# sample record from the gist: move to (1657, 325)
sample = struct.pack("<10H", 0x200,0, 0x679,0, 0x145,0, 0x0add,0x94, 0x776,0xb)
assert t.read_rec(sample) == [["move", 0.0, 1657, 325]]

evs = [["move", 0.0, -100, 50],
       ["click", 0.25, 10, 20, "left", True], ["click", 0.3, 10, 20, "left", False],
       ["key", 0.5, {"k": "shift"}, True], ["key", 0.6, {"vk": 0x41, "c": "a"}, True],
       ["key", 0.7, {"vk": 0x41, "c": "a"}, False], ["key", 0.8, {"k": "left"}, True],
       ["scroll", 0.9, 0, 0, 0, -1]]
data, skipped = t.write_rec(evs)
assert skipped == 1 and len(data) == 7 * 20
back = t.read_rec(data)
assert back[:3] == evs[:3], back
assert [e[2]["vk"] for e in back[3:]] == [0xA0, 0x41, 0x41, 0x25]
assert [e[3] for e in back[3:]] == [True, True, False, True]
assert struct.unpack_from("<IiiII", data, 6*20)[2] & 0x8000  # arrow key marked extended
try: t.read_rec(b"x" * 21); assert False
except ValueError: pass


# .trec: round trip keeps every event (scrolls too) and is compressed
trec = t.write_trec(evs)
assert trec[:2] == b"\x1f\x8b"
back, screen = t.read_trec(trec)
assert back == evs, back
import gzip; assert t.read_trec(gzip.decompress(trec))[0] == evs  # plain JSON opens too
big = [["move", i / 100, i % 1920, i % 1080] for i in range(5000)]
assert len(t.write_trec(big)) < len(t.write_rec(big)[0])  # smaller than TinyTask's .rec
r = [["click", 0, 100, 50, "left", True]]; t.rescale(r, 2, 0.5); assert r[0][2:4] == [200, 25]

# .txt script: round trip, then hand-written commands
script_evs = evs + [["key", 1.0, {"vk": None, "c": "A"}, True], ["key", 1.0, {"vk": None, "c": ";"}, True]]
txt = t.write_script(script_evs)
back = t.read_script(txt)
assert [e[0] for e in back] == [e[0] for e in script_evs]
assert [e[1] for e in back] == [e[1] for e in script_evs]
assert back[4][2] == {"vk": 0x41, "c": None} and back[-2][2] == {"vk": None, "c": "A"} and back[-1][2]["c"] == ";"
hand = t.read_script("""
# my macro
move 500 300
click left 500 300
wait 1.5
type hi
key enter
""")
assert hand[0] == ["move", 0.0, 500, 300]
assert hand[1][5] is True and hand[2][5] is False and hand[3][1] == 1.5
assert [e[2]["c"] for e in hand[3:7]] == ["h", "h", "i", "i"]
for bad in ("jump 1 2", "move 5", "click nose 1 2", "key notakey"):
    try: t.read_script(bad); assert False, bad
    except ValueError as e: assert "line 1" in str(e)


# game mode: raw "rel" moves survive .trec and .txt, and .rec skips them
g = [["move", 0.0, 960, 540], ["rel", 0.01, 5, -3], ["rel", 0.02, 12, 0], ["click", 0.03, 977, 537, "right", True]]
assert t.read_trec(t.write_trec(g))[0] == g
assert t.read_script(t.write_script(g)) == g
assert "moveby 5 -3" in t.write_script(g)
assert t.write_rec(g)[1] == 2


# macro length shown in the status bar
assert t.macro_length([]) == "0:00.0"
assert t.macro_length(evs) == "0:00.9"
assert t.macro_length([["move", 65.25, 0, 0]]) == "1:05.2" or t.macro_length([["move", 65.25, 0, 0]]) == "1:05.3"
assert t.macro_length([["move", 3725.0, 0, 0]]) == "1:02:05.0"
print("all format tests pass")
