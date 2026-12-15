"""Stand-ins for the keyboard and for the apps that receive it.

Importing this module replaces pyautogui and pydirectinput with recorders
before any project module loads them, so no test ever presses a real key,
moves the mouse or needs a display. Every test module imports it first.
"""

import random
import sys
import types
from contextlib import contextmanager
from unittest import mock


def _install_fake_libraries():
    pyautogui = types.ModuleType("pyautogui")
    pyautogui.PAUSE = 0.0
    pyautogui.FAILSAFE = True
    pyautogui.FailSafeException = type("FailSafeException", (Exception,), {})
    pyautogui.calls = []
    pyautogui.write = lambda text: pyautogui.calls.append(("write", text))
    pyautogui.press = lambda key: pyautogui.calls.append(("press", key))
    pyautogui.hotkey = lambda *keys: pyautogui.calls.append(("hotkey",) + keys)
    sys.modules["pyautogui"] = pyautogui

    pydirectinput = types.ModuleType("pydirectinput")
    pydirectinput.PAUSE = 0.0
    pydirectinput.FAILSAFE = True
    pydirectinput.FailSafeException = type("FailSafeException", (Exception,), {})
    # The keys real pydirectinput knows: unshifted US-layout characters and
    # named keys. Shifted characters ("A", "!") are missing, as in the real one.
    mapping = {char: 0 for char in "abcdefghijklmnopqrstuvwxyz0123456789`-=[]\\;',./"}
    mapping.update({name: 0 for name in (
        "space", "tab", "enter", "backspace", "esc", "shift", "ctrl", "alt",
        "capslock", "f1", "f5", "f12",
    )})
    pydirectinput.KEYBOARD_MAPPING = mapping
    pydirectinput.calls = []
    pydirectinput.keyDown = lambda key, _pause=True: pydirectinput.calls.append(("down", key))
    pydirectinput.keyUp = lambda key, _pause=True: pydirectinput.calls.append(("up", key))
    sys.modules["pydirectinput"] = pydirectinput


_install_fake_libraries()

import keys  # noqa: E402  (must load after the fakes are in place)
import tags  # noqa: E402


class FakeTyper:
    """The parts of the AutoTyper window the typing code talks to."""

    def __init__(self, speed=0):
        self.stop_flag = False
        self.keys_settled = False
        self.speed_slider = types.SimpleNamespace(value=lambda: speed)
        self.messages = []
        self.remembered = []

    def log(self, message):
        self.messages.append(message)

    def report(self, message):
        self.messages.append(message)

    def report_line(self, number):
        self.current_line = number

    def report_wait(self, seconds):
        pass

    def remember_keys(self, label):
        self.remembered.append(label)


class FakeTarget:
    """A target with no editor smarts: a terminal, a chat box, Notepad."""

    def __init__(self):
        self.text = ""
        self.events = []

    def write(self, text):
        self.text += text
        self.events.append(("write", text))

    def hotkey(self, *keys_pressed):
        self.events.append(keys_pressed)
        if keys_pressed in (("enter",), ("ctrl", "enter"), ("shift", "enter")):
            self.text += "\n"


# How far the editor indents a new line, given the text left of the caret.
# Auto Typer must produce the right file whatever the editor does here, since
# VS Code's behaviour changes with language, settings and extensions.
def keep_indent(before):
    return len(before) - len(before.lstrip(" "))


def indent_after_openers(before):
    bonus = 4 if before.rstrip().endswith((":", "{", "[", "(", "-")) else 0
    return keep_indent(before) + bonus


def random_indent(before, _random=random.Random(7)):
    return keep_indent(before) + _random.choice((0, 2, 4, 8))


INDENT_BEHAVIOURS = {
    "keeps indentation": keep_indent,
    "indents after openers": indent_after_openers,
    "indents at random": random_indent,
}


class FakeVSCode:
    """A model of VS Code's editor, as far as typing into it goes.

    It auto-closes brackets and quotes and types over the closer it added,
    auto-indents new lines with the behaviour it is given, implements Home the
    way VS Code does, and shows a suggestion popup while a word is being typed.
    Plain Enter accepts that suggestion instead of breaking the line, as in VS
    Code; Ctrl+Enter ("insert line below") does not.
    """

    PAIRS = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}
    CLOSE_BEFORE = " )]};:,."

    def __init__(self, indent_behaviour=keep_indent):
        self.lines = [""]
        self.row = 0
        self.col = 0
        self.anchor = None
        self.auto_closed = []
        self.popup = False
        self.indent_behaviour = indent_behaviour
        self.events = []

    @property
    def text(self):
        return "\n".join(self.lines)

    @staticmethod
    def _is_word(char):
        return char.isalnum() or char == "_"

    def _line(self):
        return self.lines[self.row]

    def _delete_selection(self):
        if self.anchor is None:
            return
        start, end = sorted((self.anchor, self.col))
        line = self._line()
        self.lines[self.row] = line[:start] + line[end:]
        self.col = start
        self.anchor = None

    def _insert(self, text):
        line = self._line()
        self.lines[self.row] = line[: self.col] + text + line[self.col:]
        self.col += len(text)

    def _shift_auto_closed(self, from_col):
        self.auto_closed = [
            (row, col + 1) if row == self.row and col >= from_col else (row, col)
            for row, col in self.auto_closed
        ]

    def write(self, text):
        self.events.append(("write", text))
        for char in text:
            self._type(char)

    def _type(self, char):
        self._delete_selection()
        line = self._line()
        right = line[self.col: self.col + 1]

        if self.auto_closed and self.auto_closed[-1] == (self.row, self.col) and right == char:
            self.auto_closed.pop()
            self.col += 1
        else:
            self._shift_auto_closed(self.col)
            self._insert(char)
            before = line[self.col - 2: self.col - 1] if self.col >= 2 else ""
            closes = char in self.PAIRS and (right == "" or right in self.CLOSE_BEFORE)
            if closes and char in "\"'" and self._is_word(before):
                closes = False
            if closes:
                self._insert(self.PAIRS[char])
                self.col -= 1
                self.auto_closed.append((self.row, self.col))
        self.popup = self._is_word(char)

    def _enter(self):
        self._delete_selection()
        line = self._line()
        before, after = line[: self.col], line[self.col:]
        if before.strip():
            indent = self.indent_behaviour(before)
        else:
            indent = len(before)
            before = ""  # VS Code trims a whitespace-only line it leaves
        self.lines[self.row] = before
        self.lines.insert(self.row + 1, " " * indent + after)
        self.row += 1
        self.col = indent
        self.auto_closed = []
        self.popup = False

    def hotkey(self, *pressed):
        self.events.append(pressed)
        line = self._line()

        if pressed in (("enter",), ("shift", "enter")):
            if self.popup:
                self.popup = False  # accepts the suggestion: no new line
            else:
                self._enter()
        elif pressed == ("ctrl", "enter"):
            self.anchor = None
            self.col = len(line)
            self._enter()
        elif pressed == ("esc",):
            self.popup = False
            self.anchor = None
        elif pressed == ("backspace",):
            if self.anchor is not None:
                self._delete_selection()
            elif self.col > 0:
                self.lines[self.row] = line[: self.col - 1] + line[self.col:]
                self.col -= 1
            # Deleting back into a word can bring the popup back up.
            left = self._line()[self.col - 1: self.col] if self.col else ""
            self.popup = self._is_word(left)
        elif pressed == ("space",):
            self._type(" ")
        elif pressed in (("shift", "end"), ("shift", "home")):
            self.popup = False
            if self.anchor is None:
                self.anchor = self.col
            if pressed[1] == "end":
                self.col = len(line)
            else:
                # VS Code's Home: the first non-blank column, or column 1 when
                # already there or when the line is all whitespace.
                first = len(line) - len(line.lstrip()) if line.strip() else 0
                self.col = 0 if self.col == first else first
            if self.anchor == self.col:
                self.anchor = None
        # Any other key (Ctrl+S and the like) changes nothing in the text.


@contextmanager
def typing_into(target):
    """Send every key the typer produces to `target`, with no real waiting."""
    with mock.patch.object(keys, "write", target.write), \
            mock.patch.object(keys, "hotkey", target.hotkey), \
            mock.patch("time.sleep", lambda seconds: None), \
            mock.patch.object(tags, "KEYPRESS_DELAY", 0):
        yield target


def expected_in_editor(source):
    # Blank lines come out empty, however many spaces they held in the script.
    return "\n".join(line if line.strip() else "" for line in source.splitlines())
