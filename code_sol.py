import time

import keys
import tags


class Profile:
    def __init__(self, indent):
        # Spaces per indent level VS Code uses for this format, shown in the UI.
        self.indent = indent


PROFILES = {
    "Python": Profile(4),
    "JavaScript": Profile(2),
    "TypeScript": Profile(2),
    "React (JSX)": Profile(2),
    "Java": Profile(4),
    "C": Profile(4),
    "C++": Profile(4),
    "SQL": Profile(4),
    "YAML": Profile(2),
    "TOML": Profile(4),
    "Markdown": Profile(2),
}


def get_indentation(line):
    return line[: len(line) - len(line.lstrip(" \t"))]


def set_indentation(typer, target):
    """Replace whatever VS Code auto-indented the new line with `target`.

    How far VS Code indents after Enter depends on the language, its
    editor.autoIndent setting and the extensions installed (YAML, for one,
    does not indent after "key:" by default), so it is not predicted. The
    caret sits on a whitespace-only line here: one typed space guarantees
    there is something to select, Shift+Home selects back to column 1 (Home
    on a whitespace-only line goes to column 1), and Backspace clears it.
    """
    keys.write(" ")
    keys.hotkey("shift", "home")
    keys.press("backspace")
    if target:
        keys.write(target)
    typer.log(f"  Indentation set to {len(target)}")


def clear_tail():
    """Remove what VS Code put right of the caret.

    Everything right of the caret is what VS Code inserted on its own: the
    brackets, quotes and tags it auto-closed. Shift+End selects it, a typed
    space replaces it, and Backspace deletes the space; with nothing there the
    pair changes nothing.
    """
    keys.hotkey("shift", "end")
    keys.write(" ")
    keys.press("backspace")


def press_newline(typer, shift_enter):
    clear_tail()
    if shift_enter:
        keys.hotkey("shift", "enter")
    else:
        # Ctrl+Enter is VS Code's "insert line below". With the caret at the
        # end of the line it does what Enter does, but a suggestion popup has
        # no use for it, so it can never accept a suggestion instead of
        # breaking the line, however late the popup opened.
        keys.hotkey("ctrl", "enter")
    tags.mark_typed(typer)


def clear_auto_closed(typer):
    # The last line gets no Enter, so its tail is cleared on its own.
    clear_tail()
    typer.log("  Cleared auto-closed characters after the last line")


def type_text(typer, text, line_delay, language, shift_enter=False):
    char_interval = typer.speed_slider.value() / 1000.0
    lines = text.splitlines()

    for line_idx, line in enumerate(lines):
        if typer.stop_flag:
            return

        typer.report_line(line_idx + 1)
        segments = tags.parse_line(line)

        # A line holding nothing but tags is the action itself, so it gets no
        # newline and takes no part in the indentation handling.
        if tags.line_is_tags_only(segments):
            tags.type_segments(typer, tags.actions_only(segments), char_interval)
            continue

        # The indentation is written by set_indentation, never typed with the
        # line, so it replaces the editor's auto-indent instead of adding to it.
        tags.strip_leading_indent(segments)
        tags.type_segments(typer, segments, char_interval)

        if line_idx == len(lines) - 1:
            if _ends_with_text(segments):
                clear_auto_closed(typer)
            continue
        if not tags.types_newline(lines, line_idx):
            continue

        press_newline(typer, shift_enter)
        typer.log(f"Line {line_idx + 1}: pressed Enter")

        next_index = tags.next_typed_index(lines, line_idx + 1)
        if next_index is not None:
            time.sleep(0.1)  # Let VS Code finish its auto-indent first
            next_line = lines[next_index]
            # A blank line is left empty, not filled with trailing spaces.
            target = get_indentation(next_line) if next_line.strip() else ""
            set_indentation(typer, target)

        if line_delay > 0:
            time.sleep(line_delay)


def _ends_with_text(segments):
    # After a trailing tag the caret is wherever that tag left it, so there is
    # nothing of ours to clean up.
    return bool(segments) and segments[-1][0] == "text" and segments[-1][1].strip() != ""
