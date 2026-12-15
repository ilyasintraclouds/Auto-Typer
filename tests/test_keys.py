"""The keyboard layer: Standard and Real Keystrokes modes."""

import sys
import unittest
from unittest import mock

import tests.fakes  # noqa: F401  (installs the fake input libraries)

import keys  # noqa: E402
import pyautogui  # noqa: E402  (the fake)
import pydirectinput  # noqa: E402  (the fake)


class ModeTests(unittest.TestCase):
    def tearDown(self):
        keys.set_mode(keys.STANDARD)

    def test_real_keystrokes_are_windows_only(self):
        for platform in ("darwin", "linux"):
            with self.subTest(platform=platform), mock.patch.object(sys, "platform", platform):
                self.assertFalse(keys.real_supported())
                self.assertIn("Windows", keys.real_unavailable_reason())
                keys.set_mode(keys.REAL)
                self.assertEqual(keys._mode, keys.STANDARD)

    def test_real_keystrokes_need_pydirectinput(self):
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(keys, "pydirectinput", None):
            self.assertFalse(keys.real_supported())
            self.assertIn("pip install", keys.real_unavailable_reason())

    def test_real_keystrokes_on_windows(self):
        with mock.patch.object(sys, "platform", "win32"):
            self.assertTrue(keys.real_supported())
            keys.set_mode(keys.REAL)
            self.assertEqual(keys._mode, keys.REAL)


class StandardModeTests(unittest.TestCase):
    def setUp(self):
        keys.set_mode(keys.STANDARD)
        pyautogui.calls.clear()

    def test_text_and_keys_go_through_pyautogui(self):
        with mock.patch.object(sys, "platform", "linux"):
            keys.write("hi")
            keys.press("enter")
            keys.hotkey("ctrl", "s")
        self.assertEqual(pyautogui.calls, [
            ("write", "hi"), ("press", "enter"), ("hotkey", "ctrl", "s"),
        ])

    def test_navigation_keys_get_the_extended_flag_on_windows(self):
        # pyautogui sends End and the arrows as number-pad keys, so with
        # NumLock on Shift+End selects nothing. They go out natively instead.
        sent = []
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(keys, "_send_virtual", lambda key, up: sent.append((key, up))), \
                mock.patch("time.sleep", lambda seconds: None):
            keys.hotkey("shift", "end")
        self.assertEqual(sent, [("shift", False), ("end", False), ("end", True), ("shift", True)])
        self.assertEqual(pyautogui.calls, [])


class RealModeTests(unittest.TestCase):
    def setUp(self):
        patches = [
            mock.patch.object(sys, "platform", "win32"),
            mock.patch("time.sleep", lambda seconds: None),
            mock.patch.object(keys, "_send_scan",
                              lambda key, up: pydirectinput.calls.append(("scan-up" if up else "scan-down", key))),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        keys.set_mode(keys.REAL)
        self.addCleanup(keys.set_mode, keys.STANDARD)
        pydirectinput.calls.clear()

    def test_plain_characters(self):
        keys.write("a1 ")
        self.assertEqual(pydirectinput.calls, [
            ("down", "a"), ("up", "a"), ("down", "1"), ("up", "1"),
            ("down", "space"), ("up", "space"),
        ])

    def test_shifted_characters_hold_shift(self):
        keys.write("A!")
        self.assertEqual(pydirectinput.calls, [
            ("down", "shift"), ("down", "a"), ("up", "a"), ("up", "shift"),
            ("down", "shift"), ("down", "1"), ("up", "1"), ("up", "shift"),
        ])

    def test_characters_without_a_key_are_skipped_and_counted(self):
        keys.write("é😀x")
        self.assertEqual(keys.skipped, 2)
        self.assertEqual(pydirectinput.calls, [("down", "x"), ("up", "x")])

    def test_extended_keys_bypass_pydirectinput(self):
        # pydirectinput's own End types "1" with NumLock on.
        keys.hotkey("shift", "end")
        self.assertEqual(pydirectinput.calls, [
            ("down", "shift"), ("scan-down", "end"), ("scan-up", "end"), ("up", "shift"),
        ])


if __name__ == "__main__":
    unittest.main()
