"""The More prompt stays on one row. echo() word-wraps by default, so the prompt is written without wrapping, and it fits
in a 40-column terminal. Each redraw erases only the cursor's row, so a wrapped prompt leaves stale rows behind."""

import importlib
import inspect

echo_mod = importlib.import_module("bbsengine6.io.echo")


def test_the_prompt_fits_in_a_40_column_terminal():
    assert len(echo_mod.PAGER_PROMPT) <= 40, len(echo_mod.PAGER_PROMPT)


def test_the_prompt_is_written_without_word_wrap(monkeypatch):
    calls = []
    monkeypatch.setattr(echo_mod, "echo", lambda text="", **k: calls.append((text, k)))
    echo_mod._pager_prompt(echo_mod.PAGER_PROMPT)
    assert len(calls) == 1
    _, kwargs = calls[0]
    assert kwargs.get("wordwrap") is False
    assert kwargs.get("end", "") == ""


def test_the_prompt_uses_the_pager_writer():
    src = inspect.getsource(echo_mod._pager_prompt)
    assert "wordwrap=False" in src
