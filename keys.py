"""Every key the typer sends goes out through here.

Two modes:

- "standard" sends virtual-key input through pyautogui. It works everywhere.
- "real" sends hardware scan codes through pydirectinput, the way a physical
  keyboard does, so apps that ignore virtual-key input (games, remote
  desktops, anything reading DirectInput) still see the keystrokes. It is
  Windows only, because pydirectinput is.
"""

import ctypes
import sys
import time

import pyautogui

try:
    import pydirectinput
except ImportError:
    pydirectinput = None


STANDARD = "standard"
REAL = "real"

_mode = STANDARD
# Characters that had no key on the keyboard in real mode, so were not typed.
skipped = 0


def real_supported():
    return sys.platform == "win32" and pydirectinput is not None


def real_unavailable_reason():
    if sys.platform != "win32":
        return "Real keystrokes are only available on Windows."
    if pydirectinput is None:
        return "Real keystrokes need pydirectinput:  pip install pydirectinput"
    return ""


def set_mode(mode):
    global _mode, skipped
    if mode == REAL and not real_supported():
        mode = STANDARD
    _mode = mode
    skipped = 0
    if mode == REAL:
        # The typer paces itself, so pydirectinput must not add its own 0.1s
        # to every key. Its failsafe stays on, like pyautogui's.
        pydirectinput.PAUSE = pyautogui.PAUSE
        pydirectinput.FAILSAFE = True


def failsafe_errors():
    errors = [pyautogui.FailSafeException]
    if pydirectinput is not None:
        errors.append(pydirectinput.FailSafeException)
    return tuple(errors)


# --------------------------------------------------------------------------
# Windows virtual-key and scan-code plumbing
# --------------------------------------------------------------------------

# The arrows, Home, End, Page Up/Down, Insert, Delete and the Windows key are
# "extended" keys: the same scan code as a number-pad key plus a flag saying
# it is the real one. Neither pyautogui nor pydirectinput sets that flag for
# all of them, so with NumLock on Windows reads them as number-pad keys: End
# types "1", Home "7", Delete ".", and Shift is dropped, so Shift+End and
# Shift+Left select nothing. These keys are sent here instead, flagged.
VK_CODES = {
    "shift": 0x10,
    "ctrl": 0x11,
    "alt": 0x12,
    "win": 0x5B,
    "apps": 0x5D,
    "altright": 0xA5,
    "printscreen": 0x2C,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "insert": 0x2D,
    "delete": 0x2E,
}
EXTENDED = {
    "win", "apps", "altright", "printscreen", "pageup", "pagedown", "end", "home",
    "left", "up", "right", "down", "insert", "delete",
}
NAVIGATION = EXTENDED - {"win", "apps", "altright", "printscreen"}

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
MAPVK_VK_TO_VSC = 0

# Characters typed by holding Shift, mapped to the key actually pressed.
# pydirectinput knows no shifted key: press("A") and press("!") are dropped
# without a word, so every one of these is driven by hand.
SHIFTED = {
    "~": "`", "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6",
    "&": "7", "*": "8", "(": "9", ")": "0", "_": "-", "+": "=", "{": "[",
    "}": "]", "|": "\\", ":": ";", '"': "'", "<": ",", ">": ".", "?": "/",
}


def _scan_code(key):
    return ctypes.windll.user32.MapVirtualKeyW(VK_CODES[key], MAPVK_VK_TO_VSC)


def _send_virtual(key, up):
    flags = (KEYEVENTF_EXTENDEDKEY if key in EXTENDED else 0) | (KEYEVENTF_KEYUP if up else 0)
    ctypes.windll.user32.keybd_event(VK_CODES[key], _scan_code(key), flags, 0)


def _send_scan(key, up):
    # The same SendInput call pydirectinput makes, with the extended flag set.
    flags = KEYEVENTF_SCANCODE | KEYEVENTF_EXTENDEDKEY | (KEYEVENTF_KEYUP if up else 0)
    extra = ctypes.c_ulong(0)
    inner = pydirectinput.Input_I()
    inner.ki = pydirectinput.KeyBdInput(0, _scan_code(key), flags, 0, ctypes.pointer(extra))
    event = pydirectinput.Input(ctypes.c_ulong(1), inner)
    pydirectinput.SendInput(1, ctypes.pointer(event), ctypes.sizeof(event))


# --------------------------------------------------------------------------
# Real mode: pydirectinput
# --------------------------------------------------------------------------

def _real_down(key):
    if key in EXTENDED:
        _send_scan(key, up=False)
    else:
        pydirectinput.keyDown(key, _pause=False)


def _real_up(key):
    if key in EXTENDED:
        _send_scan(key, up=True)
    else:
        pydirectinput.keyUp(key, _pause=False)


def _real_known(key):
    return key in EXTENDED or key in pydirectinput.KEYBOARD_MAPPING


def _real_combo(keys):
    # A shifted character inside a combination ("Ctrl + +") is its base key
    # with Shift added, since pydirectinput has no key for the character.
    resolved = []
    for key in keys:
        if key in SHIFTED:
            resolved += ["shift", SHIFTED[key]]
        elif len(key) == 1 and key.isupper():
            resolved += ["shift", key.lower()]
        else:
            resolved.append(key)

    unique = list(dict.fromkeys(resolved))
    if not all(_real_known(key) for key in unique):
        return False
    for key in unique:
        _real_down(key)
        time.sleep(0.01)
    for key in reversed(unique):
        _real_up(key)
        time.sleep(0.01)
    time.sleep(pydirectinput.PAUSE)
    return True


def _real_char(char):
    global skipped
    if char == "\t":
        key = "tab"
    elif char == " ":
        key = "space"
    else:
        key = char
    if not _real_combo([key]):
        # Accents, emoji and anything non-Latin have no key on the US layout
        # pydirectinput knows, so they are counted and reported, not typed.
        skipped += 1


# --------------------------------------------------------------------------
# What the typer calls
# --------------------------------------------------------------------------

def write(text):
    if _mode == REAL:
        for char in text:
            _real_char(char)
    else:
        pyautogui.write(text)


def hotkey(*keys):
    if _mode == REAL:
        _real_combo(keys)
        return

    native = (
        sys.platform == "win32"
        and any(key in NAVIGATION for key in keys)
        and all(key in VK_CODES for key in keys)
    )
    if not native:
        if len(keys) == 1:
            pyautogui.press(keys[0])
        else:
            pyautogui.hotkey(*keys)
        return

    for key in keys:
        _send_virtual(key, up=False)
        time.sleep(0.01)
    for key in reversed(keys):
        _send_virtual(key, up=True)
        time.sleep(0.01)
    time.sleep(pyautogui.PAUSE)


def press(key):
    hotkey(key)
