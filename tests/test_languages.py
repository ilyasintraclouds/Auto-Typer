"""Each language preset must type its sample into the target exactly.

Code languages are typed into a model of VS Code, under several auto-indent
behaviours: the file must come out the same whatever the editor does. Plain
Text is typed into a target with no editor smarts, character for character.
"""

import os
import unittest

from tests.fakes import (
    INDENT_BEHAVIOURS,
    FakeTarget,
    FakeTyper,
    FakeVSCode,
    expected_in_editor,
    typing_into,
)

import code_sol  # noqa: E402
import plain_text_sol  # noqa: E402


SAMPLES = os.path.join(os.path.dirname(__file__), "samples")


def sample(name):
    with open(os.path.join(SAMPLES, name), encoding="utf-8") as handle:
        return handle.read()


def type_code(language, text, behaviour):
    with typing_into(FakeVSCode(behaviour)) as editor:
        code_sol.type_text(FakeTyper(), text, 0, language)
    return editor


class CodeLanguageTests(unittest.TestCase):
    def assert_types_exactly(self, language, text):
        for name, behaviour in INDENT_BEHAVIOURS.items():
            with self.subTest(language=language, editor=name):
                editor = type_code(language, text, behaviour)
                self.assertEqual(editor.text, expected_in_editor(text))

    def test_python(self):
        self.assert_types_exactly("Python", sample("python.txt"))

    def test_yaml(self):
        self.assert_types_exactly("YAML", sample("yaml.txt"))

    def test_toml(self):
        self.assert_types_exactly("TOML", sample("toml.txt"))

    def test_markdown(self):
        self.assert_types_exactly("Markdown", sample("markdown.txt"))

    def test_javascript(self):
        self.assert_types_exactly("JavaScript", (
            "function average(numbers) {\n"
            "  if (!numbers.length) {\n"
            "    return 0;\n"
            "  }\n"
            "  return numbers.reduce((a, b) => a + b, 0) / numbers.length;\n"
            "}\n"
            "const config = { name: \"auto-typer\", tags: [\"a\", 'b'] };\n"
        ))

    def test_every_language_in_the_dropdown_is_covered(self):
        self.assertEqual(
            set(code_sol.PROFILES),
            {"Python", "JavaScript", "TypeScript", "React (JSX)", "Java", "C",
             "C++", "SQL", "YAML", "TOML", "Markdown"},
        )

    def test_suggestion_popup_never_eats_a_line(self):
        # VS Code's popup can be up when the line ends; Enter would accept the
        # suggestion and the line would never break. Each of these lines ends
        # mid-word, which leaves the popup open in the model.
        text = "self.name = name\nreturn results\ncount = total"
        editor = type_code("Python", text, INDENT_BEHAVIOURS["keeps indentation"])
        self.assertEqual(editor.text, text)
        self.assertNotIn(("enter",), editor.events)

    def test_auto_closed_brackets_are_not_doubled(self):
        text = 'call(["a", {"b": (1, 2)}])\nlast = {"open": ['
        editor = type_code("JavaScript", text, INDENT_BEHAVIOURS["keeps indentation"])
        self.assertEqual(editor.text, text)

    def test_tag_lines_are_actions_not_text(self):
        text = "x = 1\n<KeyPress> Ctrl + S <KeyPress>\ny = 2"
        editor = type_code("Python", text, INDENT_BEHAVIOURS["keeps indentation"])
        self.assertEqual(editor.text, "x = 1y = 2")
        self.assertIn(("ctrl", "s"), editor.events)


class PlainTextTests(unittest.TestCase):
    def type_plain(self, text, shift_enter=False):
        with typing_into(FakeTarget()) as target:
            plain_text_sol.type_text(FakeTyper(), text, 0, shift_enter)
        return target

    def test_typed_exactly_as_written(self):
        text = sample("plain.txt")
        self.assertEqual(self.type_plain(text).text, text)

    def test_indentation_and_tabs_are_typed_not_managed(self):
        target = self.type_plain("a\n    b\n\tc")
        self.assertEqual(target.text, "a\n    b\n\tc")
        writes = "".join(value for kind, value in
                         (event for event in target.events if event[0] == "write"))
        self.assertEqual(writes, "a    b\tc")

    def test_no_editor_handling_at_all(self):
        # Plain text never selects, deletes or clears: only text and newlines.
        target = self.type_plain(sample("plain.txt"))
        for event in target.events:
            if event[0] != "write":
                self.assertEqual(event, ("ctrl", "enter"))

    def test_shift_enter_option(self):
        target = self.type_plain("one\ntwo", shift_enter=True)
        self.assertEqual(target.text, "one\ntwo")
        self.assertIn(("shift", "enter"), target.events)


if __name__ == "__main__":
    unittest.main()
