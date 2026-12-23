"""An on-screen keyboard for typing with a controller."""
from PyQt6.QtWidgets import QDialog, QGridLayout, QLineEdit, QPushButton, QSizePolicy

LETTERS = ["1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm_.@"]
SYMBOLS = ["1234567890", "!@#$%^&*()", "-_=+[]{}\\|", ";:'\",.<>/?"]
ACTIONS = ["Shift", "Symbols", "Space", "Delete", "Done"]           # each two keys wide


class Keyboard(QDialog):
    """exec() it, then read text()."""

    def __init__(self, parent, field):
        super().__init__(parent)
        self.setWindowTitle(field.placeholderText() or "Type")
        self.row, self.col, self.shift, self.symbols = 1, 0, False, False
        grid = QGridLayout(self)
        grid.setContentsMargins(24, 24, 24, 24)
        self.line = QLineEdit(field.text(), echoMode=field.echoMode(), maxLength=field.maxLength())
        grid.addWidget(self.line, 0, 0, 1, 10)
        self.keys = [[QPushButton(clicked=lambda _, r=r, c=c: self.type(r, c)) for c in range(10)] for r in range(4)]
        for r, keys in enumerate(self.keys):
            for c, key in enumerate(keys):
                grid.addWidget(key, r + 1, c)
        slots = (self.toggle_shift, self.toggle_symbols, lambda: self.line.insert(" "), self.line.backspace, self.accept)
        self.keys.append([QPushButton(name, clicked=slot) for name, slot in zip(ACTIONS, slots)])
        for c, key in enumerate(self.keys[4]):
            grid.addWidget(key, 5, c * 2, 1, 2)
        for keys in self.keys:
            for key in keys:
                key.setAutoDefault(False)
                key.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.label()
        self.keys[1][0].setFocus()

    def text(self):
        return self.line.text()

    def characters(self):
        rows = SYMBOLS if self.symbols else LETTERS
        return [row.upper() for row in rows] if self.shift and not self.symbols else rows

    def label(self):
        for keys, characters in zip(self.keys, self.characters()):
            for key, character in zip(keys, characters):
                key.setText(character.replace("&", "&&"))           # a single & would underline the next letter

    def type(self, r, c):
        self.line.insert(self.characters()[r][c])

    def toggle_shift(self):
        self.shift = not self.shift
        self.label()

    def toggle_symbols(self):
        self.symbols = not self.symbols
        self.label()

    def controller(self, button):
        moves = {"up": (-1, 0), "down": (1, 0), "left": (0, -1), "right": (0, 1)}
        if button in moves:
            down, across = moves[button]
            row = (self.row + down) % 5
            if row == 4 and self.row != 4:
                self.col //= 2
            elif self.row == 4 and row != 4:
                self.col *= 2
            self.row, self.col = row, (self.col + across) % len(self.keys[row])
            self.keys[self.row][self.col].setFocus()
        elif button == "a":
            self.keys[self.row][self.col].click()
        elif button == "b":
            self.reject()
        elif button == "x":
            self.line.backspace()
        elif button == "y":
            self.line.insert(" ")
        elif button == "lb":
            self.toggle_shift()
        elif button == "rb":
            self.toggle_symbols()
        elif button == "start":
            self.accept()
