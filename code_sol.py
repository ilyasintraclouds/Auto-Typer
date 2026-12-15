import time

import keys
import tags


class Profile:
    """How VS Code behaves while a file of one language is being typed."""

    def __init__(self, indent, indent_after, dedent_after=(), comment=None):
        # Spaces per indent level, as VS Code inserts them for this language.
        self.indent = indent
        # A line ending in one of these makes VS Code indent the next line.
        self.indent_after = set(indent_after)
        # A line starting with one of these makes VS Code dedent the next line.
        self.dedent_after = tuple(dedent_after)
        # A whole-line comment never changes the next line's indentation.
        self.comment = comment


BRACKETS = ("(", "[", "{")

PROFILES = {
    "Python": Profile(
        4,
        BRACKETS + (":",),
        ("break", "continue", "pass", "raise", "return"),
        comment="#",
    ),
    "JavaScript": Profile(2, BRACKETS, comment="//"),
    "TypeScript": Profile(2, BRACKETS, comment="//"),
    "React (JSX)": Profile(2, BRACKETS, comment="//"),
    "Java": Profile(4, BRACKETS, comment="//"),
    "C": Profile(4, BRACKETS, comment="//"),
    "C++": Profile(4, BRACKETS, comment="//"),
    "SQL": Profile(4, BRACKETS, comment="--"),
    # YAML indents after "key:" and after a bare "-" list marker.
    "YAML": Profile(2, BRACKETS + (":", "-")),
    # TOML only indents inside a multi-line array or inline table.
    "TOML": Profile(4, ("[", "{")),
    # Markdown keeps the previous line's indentation and nothing more.
    "Markdown": Profile(2, ()),
}


def get_indentation(line):
    return line[: len(line) - len(line.lstrip(" \t"))]


def auto_indent_after(profile, line, line_indent):
    """The indentation VS Code gives the line after `line` when Enter is pressed."""
    content = line.rstrip(" \t")
    if not content.strip():
        # A whitespace-only line passes its indentation straight down.
        return line_indent
    if profile.comment and content.lstrip().startswith(profile.comment):
        return line_indent
    if content[-1] in profile.indent_after:
        return line_indent + " " * profile.indent
    if _starts_with_statement(content, profile.dedent_after):
        return line_indent[: -profile.indent] if len(line_indent) >= profile.indent else ""
    return line_indent


def _starts_with_statement(line, keywords):
    statement = line.strip()
    return any(
        statement == keyword
        or statement.startswith(keyword + " ")
        or statement.startswith(keyword + "\t")
        or statement.startswith(keyword + "(")
        or statement.startswith(keyword + "#")
        for keyword in keywords
    )


def adjust_indentation(typer, current, target, char_interval):
    # Character counts, not levels: an indent that is not a whole multiple of
    # the indent size (aligned continuation lines) must survive intact.
    delta = len(target) - len(current)
    typer.log(f"  Indent adjust: current={len(current)}, target={len(target)}, delta={delta}")

    if delta < 0:
        # Shift+Left selects one character per press, then one Backspace
        # deletes the selection. A Backspace per space would delete a whole tab
        # stop each time under editor.useTabStops and overshoot column 0.
        for _ in range(-delta):
            keys.hotkey("shift", "left")
            time.sleep(char_interval * 0.2)
        keys.press("backspace")
        time.sleep(0.02)
    elif delta > 0:
        keys.write(" " * delta)
        time.sleep(char_interval * 0.5)


def press_newline(typer, shift_enter):
    # Everything right of the caret is what VS Code inserted on its own: the
    # closing brackets, quotes and tags it auto-closed. Selecting it first
    # makes Enter replace it, so no auto-closed character survives and no
    # closer is ever pushed down onto the next line.
    keys.hotkey("shift", "end")
    if shift_enter:
        keys.hotkey("shift", "enter")
    else:
        keys.press("enter")
    tags.mark_typed(typer)


def clear_auto_closed(typer):
    # The last line gets no Enter to swallow what VS Code auto-closed. Typing a
    # space over the selection and deleting it again removes that tail, and
    # changes nothing when there is no tail.
    keys.hotkey("shift", "end")
    keys.press("space")
    keys.press("backspace")
    typer.log("  Cleared auto-closed characters after the last line")


def type_text(typer, text, line_delay, language, shift_enter=False):
    profile = PROFILES[language]
    char_interval = typer.speed_slider.value() / 1000.0
    lines = text.splitlines()

    # The indentation actually sitting on the editor line being typed.
    current_indent = ""
    # Tag-only lines eat the newline around them, so several script lines can
    # land on one editor line. VS Code auto-indents from that whole line.
    editor_line = None

    for line_idx, line in enumerate(lines):
        if typer.stop_flag:
            return

        typer.report_line(line_idx + 1)
        segments = tags.parse_line(line)

        # A line holding nothing but tags is the action itself, so it gets no
        # newline and takes no part in the indentation bookkeeping.
        if tags.line_is_tags_only(segments):
            tags.type_segments(typer, tags.actions_only(segments), char_interval)
            continue

        if editor_line is None:
            editor_line = ""

        # The indentation is written by adjust_indentation, never typed, so the
        # editor's own auto-indent is corrected rather than added to.
        tags.strip_leading_indent(segments)
        tags.type_segments(typer, segments, char_interval)
        editor_line += line

        if line_idx == len(lines) - 1:
            if _ends_with_text(segments):
                clear_auto_closed(typer)
            continue
        if not tags.types_newline(lines, line_idx):
            continue

        press_newline(typer, shift_enter)
        typer.log(f"Line {line_idx + 1}: pressed Enter")

        if editor_line.strip():
            line_indent = current_indent
            full_line = line_indent + editor_line.lstrip(" \t")
        else:
            # A blank line keeps whatever VS Code auto-indented it with, and
            # that is what the next line inherits.
            full_line = current_indent
            line_indent = current_indent
        auto_indent = auto_indent_after(profile, full_line, line_indent)
        editor_line = None

        next_index = tags.next_typed_index(lines, line_idx + 1)
        if next_index is None:
            current_indent = auto_indent
        else:
            time.sleep(0.2)  # Give VS Code time to auto-indent
            next_line = lines[next_index]
            if next_line.strip():
                target = get_indentation(next_line)
                typer.log(f"  auto_indent={len(auto_indent)}, target={len(target)}")
                adjust_indentation(typer, auto_indent, target, char_interval)
                current_indent = target
            else:
                # Leave a blank line's auto-indent alone: VS Code trims it once
                # the caret leaves, and the line after it needs it to inherit.
                current_indent = auto_indent

        if line_delay > 0:
            time.sleep(line_delay)


def _ends_with_text(segments):
    # After a trailing tag the caret is wherever that tag left it, so there is
    # nothing of ours to clean up.
    return bool(segments) and segments[-1][0] == "text" and segments[-1][1].strip() != ""
