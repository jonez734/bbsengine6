"""PTY regression coverage for visual editor redraw and hard line breaks."""

from __future__ import annotations

import pytest

pytest.importorskip("pexpect")
pytest.importorskip("pyte")

Screen = pytest.importorskip("_pty_screen").Screen


VISUAL_EDITOR_PROGRAM = """
from argparse import Namespace
from bbsengine6.ed import run
value = run(Namespace(debug=False), moniker="", mode="visual", standalone=False)
sys.stdout.write("\\nRESULT=%r\\n" % value)
sys.stdout.flush()
"""

CLI_EDITOR_PROGRAM = """
from bbsengine6.ed.cli import main
status = main([])
sys.stdout.write("\\nCLI_STATUS=%s\\n" % status)
sys.stdout.flush()
"""


def test_typed_text_is_visible_on_correct_rows_across_enter():
    screen = Screen(VISUAL_EDITOR_PROGRAM, rows=24, cols=80)
    try:
        screen.pump(0.3)
        screen.type("first", pause=0.25)
        assert screen.wait_for("first"), screen.text()

        screen.key("\r", pause=0.25)
        screen.type("second", pause=0.25)
        assert screen.wait_for("second"), screen.text()

        first_row = screen.find("first")
        second_row = screen.find("second")
        assert first_row is not None, screen.text()
        assert second_row == first_row + 1, screen.text()
        assert screen.cursor()[0] == second_row, screen.text()
        assert b"\x1b[1;23r" not in screen.raw
        assert b"\x1b[r" not in screen.raw

        # Ctrl-K X prompts because the unsaved buffer is modified; discard it
        # so the test leaves no file behind.
        screen.key("\x0bx", pause=0.3)
        assert screen.wait_for("Modified:"), screen.text()
        screen.key("d", pause=0.3)
        screen.wait_exit()
        assert screen.result() == repr("first\nsecond")
    finally:
        screen.close()


def test_standalone_cli_clears_bottom_bar_and_resets_scroll_region():
    screen = Screen(CLI_EDITOR_PROGRAM, rows=24, cols=80)
    try:
        assert screen.wait_for("(new file)"), screen.text()
        screen.key("\x0bx", pause=0.3)
        screen.wait_exit()

        assert b"\x1b[1;23r" in screen.raw
        assert b"\x1b[r" in screen.raw
        assert screen.result("CLI_STATUS") == "0"
        assert all("(new file)" not in row for row in screen.rows_text())
    finally:
        screen.close()


def test_search_prompt_input_starts_after_bottom_bar_label():
    screen = Screen(VISUAL_EDITOR_PROGRAM, rows=24, cols=80)
    try:
        screen.pump(0.3)
        screen.key("\x0bf", pause=0.3)
        assert screen.wait_for("Find:"), screen.text()
        prompt_row = screen.find("Find:")
        assert prompt_row is not None
        assert screen.cursor() == (prompt_row, len("Find: ")), screen.text()

        screen.type("needle", pause=0.3)
        assert screen.row(prompt_row).startswith("Find: needle"), screen.text()
        assert screen.cursor() == (prompt_row, len("Find: needle")), screen.text()

        screen.key("\r", pause=0.3)
        options = "Options: I=ignore case R=replace B=backwards K=block: "
        assert screen.wait_for("Options:"), screen.text()
        options_row = screen.find("Options:")
        assert options_row is not None
        assert screen.cursor() == (options_row, len(options)), screen.text()
        screen.key("\r", pause=0.3)
        screen.key("\x0bx", pause=0.3)
        screen.wait_exit()
    finally:
        screen.close()


def test_filename_prompt_input_starts_after_bottom_bar_label():
    screen = Screen(VISUAL_EDITOR_PROGRAM, rows=24, cols=80)
    try:
        screen.pump(0.3)
        screen.key("\x0bs", pause=0.3)
        assert screen.wait_for("Save as:"), screen.text()
        prompt_row = screen.find("Save as:")
        assert prompt_row is not None
        assert screen.cursor() == (prompt_row, len("Save as: ")), screen.text()

        # Empty Enter cancels Save As and does not create a file.
        screen.key("\r", pause=0.3)
        screen.key("\x0bx", pause=0.3)
        screen.wait_exit()
    finally:
        screen.close()


def test_wrapped_partial_word_stays_visible_and_cursor_follows_it():
    screen = Screen(VISUAL_EDITOR_PROGRAM, rows=24, cols=80)
    text = "a" * 70 + " " + "abcdefghij"
    try:
        screen.pump(0.3)
        screen.type(text, pause=0.3)
        assert screen.wait_for("abcdefghij"), screen.text()

        first_row = screen.find("a" * 50)
        continuation_row = screen.find("abcdefghij")
        assert first_row is not None, screen.text()
        assert continuation_row == first_row + 1, screen.text()
        # The continuation prefix "1a: " occupies four columns; the cursor is
        # after all ten characters of the word.
        assert screen.cursor() == (continuation_row, 14), screen.text()

        screen.key(bytes([11]) + b"x", pause=0.3)
        assert screen.wait_for("Modified:"), screen.text()
        screen.key("d", pause=0.3)
        screen.wait_exit()
    finally:
        screen.close()
