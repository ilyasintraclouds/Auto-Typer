"""<KeyPress> and <Wait> tags: parsing, validation and how they run."""

import unittest
from unittest import mock

from tests.fakes import FakeTarget, FakeTyper, typing_into

import plain_text_sol  # noqa: E402
import tags  # noqa: E402


class ParseKeysTests(unittest.TestCase):
    def test_single_key(self):
        self.assertEqual(tags.parse_keys("Enter"), ([["enter"]], None))

    def test_combination(self):
        self.assertEqual(tags.parse_keys("Ctrl + Shift + P"), ([["ctrl", "shift", "p"]], None))

    def test_space_starts_the_next_press(self):
        self.assertEqual(tags.parse_keys("Right Right Right"), ([["right"]] * 3, None))
        self.assertEqual(tags.parse_keys("Ctrl + A Ctrl + C"), ([["ctrl", "a"], ["ctrl", "c"]], None))

    def test_two_word_key_names(self):
        self.assertEqual(tags.parse_keys("Page Up"), ([["pageup"]], None))

    def test_errors(self):
        self.assertIsNotNone(tags.parse_keys("")[1])
        self.assertIsNotNone(tags.parse_keys("Ctrl +")[1])
        self.assertIsNotNone(tags.parse_keys("+ C")[1])
        self.assertIsNotNone(tags.parse_keys("NoSuchKey")[1])


class ParseWaitTests(unittest.TestCase):
    def test_units(self):
        self.assertEqual(tags.parse_wait("120"), (120.0, None))
        self.assertEqual(tags.parse_wait("500ms"), (0.5, None))
        self.assertEqual(tags.parse_wait("2m"), (120.0, None))
        self.assertEqual(tags.parse_wait("1.5 sec"), (1.5, None))

    def test_errors(self):
        self.assertIsNotNone(tags.parse_wait("soon")[1])
        self.assertIsNotNone(tags.parse_wait("-1")[1])


class LineTests(unittest.TestCase):
    def test_parse_line_mixes_text_and_tags(self):
        self.assertEqual(
            tags.parse_line("git status <KeyPress> Enter <KeyPress>"),
            [("text", "git status "), ("key", [["enter"]])],
        )

    def test_closing_slash_is_accepted(self):
        self.assertEqual(tags.parse_line("<Wait> 3 </Wait>"), [("wait", 3.0)])

    def test_tag_only_lines(self):
        self.assertTrue(tags.line_is_tags_only(tags.parse_line("  <KeyPress> Up <KeyPress>  ")))
        self.assertFalse(tags.line_is_tags_only(tags.parse_line("ls <KeyPress> Up <KeyPress>")))
        self.assertFalse(tags.line_is_tags_only(tags.parse_line("plain")))

    def test_newline_rules(self):
        lines = ["one", "<KeyPress> Enter <KeyPress>", "two", "", "<Wait> 1 <Wait>", "three"]
        self.assertFalse(tags.types_newline(lines, 0))  # tag-only line below
        self.assertTrue(tags.types_newline(lines, 2))   # ordinary line below
        self.assertTrue(tags.types_newline(lines, 3))   # an empty line keeps its newline
        self.assertFalse(tags.types_newline(lines, 5))  # the last line

    def test_validate(self):
        self.assertEqual(tags.validate("echo <KeyPress> Enter <KeyPress>"), [])
        self.assertEqual(len(tags.validate("echo <KeyPress> Enter")), 1)
        self.assertEqual(len(tags.validate("<Wait> later <Wait>")), 1)


class RunTests(unittest.TestCase):
    def run_plain(self, text):
        typer = FakeTyper()
        target = FakeTarget()
        record_wait = lambda _typer, seconds: target.events.append(("wait", seconds))
        # Waits are recorded, not slept, so the real delay can stay in place.
        with typing_into(target), mock.patch.object(tags, "rest", record_wait), \
                mock.patch.object(tags, "KEYPRESS_DELAY", 1.0):
            plain_text_sol.type_text(typer, text, 0)
        return target, typer

    def test_reverse_search_example(self):
        # One second before and after each press; back-to-back presses share
        # the pause; the space between two tags is layout and is not typed.
        target, typer = self.run_plain(
            "<KeyPress> Ctrl + R <KeyPress>\n"
            "docker volume <KeyPress> Right <KeyPress> <KeyPress> Enter <KeyPress>"
        )
        self.assertEqual(target.events, [
            ("wait", 1.0), ("ctrl", "r"), ("wait", 1.0),
            ("write", "d"), ("write", "o"), ("write", "c"), ("write", "k"),
            ("write", "e"), ("write", "r"), ("write", " "), ("write", "v"),
            ("write", "o"), ("write", "l"), ("write", "u"), ("write", "m"),
            ("write", "e"), ("write", " "),
            ("wait", 1.0), ("right",), ("wait", 1.0),
            ("enter",), ("wait", 1.0),
        ])
        self.assertEqual(typer.remembered, ["Ctrl + R", "Right", "Enter"])

    def test_keypress_delay_is_one_second(self):
        self.assertEqual(tags.KEYPRESS_DELAY, 1.0)

    def test_text_between_tags_is_typed(self):
        target, _ = self.run_plain("<KeyPress> Home <KeyPress> # <KeyPress> End <KeyPress>")
        self.assertIn(("write", "#"), target.events)

    def test_wait_tag_waits(self):
        typer = FakeTyper()
        with typing_into(FakeTarget()), mock.patch.object(tags, "hold") as hold:
            plain_text_sol.type_text(typer, "a <Wait> 2.5 <Wait> b", 0)
        hold.assert_called_once_with(typer, 2.5)


if __name__ == "__main__":
    unittest.main()
