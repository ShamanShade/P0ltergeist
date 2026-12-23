# PyInstaller recipe for P0ltergeist.exe:  pip install pyinstaller  &&  pyinstaller --noconfirm p0ltergeist.spec
# tinyrec is found by name because P0ltergeist.exe --tinyrec imports it.
a = Analysis(["P0ltergeist.pyw"], pathex=["tinyrec", "."], datas=[("icon.png", "."), ("ember.png", ".")],
             hiddenimports=["tinyrec", "_version", "pynput.keyboard._win32", "pynput.mouse._win32"], noarchive=False)
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="P0ltergeist", icon="icon.ico", console=False, upx=False)
COLLECT(exe, a.binaries, a.datas, name="P0ltergeist", upx=False)
