"""The standalone staged inbox keeps input on the prompt row after bottombar init."""

from __future__ import annotations

import pytest

pytest.importorskip("pexpect")
pytest.importorskip("pyte")

Screen = pytest.importorskip("_pty_screen").Screen


INBOX_PROGRAM = r"""
from bbsengine6 import io
from bbsengine6.message.inbox import run_inbox

class FakeMessageClient:
    def list_pending(self, moniker):
        return {"ok": True, "messages": []}

    def commit(self, *, moniker, batch_id, operations):
        return {"ok": True, "results": []}

# A standalone invocation starts after shell/auth output, unlike LO and casino,
# which already own an initialized screen. Position near the bottom so the
# inbox's bottombar initialization exercises the scroll-region boundary.
for _ in range(20):
    io.echo("previous command output")

result = run_inbox(FakeMessageClient(), "jam")
sys.stdout.write("\nRESULT=%r\n" % result)
sys.stdout.flush()
"""


def test_standalone_message_inbox_keeps_typed_input_on_prompt_row():
    screen = Screen(INBOX_PROGRAM, rows=24, cols=80)
    try:
        assert screen.wait_for("inbox>"), screen.text()
        prompt = "inbox> "
        prompt_marker = "inbox>"
        prompt_row = screen.find(prompt_marker)
        assert prompt_row is not None, screen.text()
        prompt_col = screen.row(prompt_row).find(prompt_marker) + len(prompt)
        cursor_before_typing = screen.cursor()

        def assert_input_stays_on_prompt(typed):
            input_row = screen.find(prompt + typed)
            cursor = screen.cursor()
            assert (
                cursor_before_typing[0] == prompt_row
                and input_row == prompt_row
                and cursor == (prompt_row, prompt_col + len(typed))
            ), (
                f"input left the prompt row; before={cursor_before_typing}, "
                f"after={cursor}\n{screen.text()}"
            )

        typed = "q"
        screen.type(typed, pause=0.2)
        assert_input_stays_on_prompt(typed)
        for character in "uit":
            screen.type(character, pause=0.2)
            typed += character
            assert_input_stays_on_prompt(typed)

        screen.key("\r", pause=0.3)
        assert screen.wait_for("RESULT=True"), screen.text()
        screen.wait_exit()
    finally:
        screen.close()
