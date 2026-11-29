"""echo_file pauses with an inputboolean() "More?" prompt, not a bare input().

input() reads the process stdin, which is not the BBS terminal's keys. inputboolean() reads the terminal, so the pause
behaves like every other prompt. Answering N stops the file early.
"""

import importlib
import inspect
import os
import tempfile

echo_mod = importlib.import_module("bbsengine6.io.echo")
inputboolean_mod = importlib.import_module("bbsengine6.io.inputboolean")


def _write(lines):
    fd, path = tempfile.mkstemp(suffix=".txt")
    with os.fdopen(fd, "w") as f:
        f.write("".join(f"line {i}\n" for i in range(lines)))
    return path


def test_the_pause_does_not_use_bare_input():
    src = inspect.getsource(echo_mod.echo_file)
    assert "input(" not in src.replace("inputboolean(", "").replace("inputchoice(", "")


def test_the_pause_asks_more_with_inputboolean(monkeypatch):
    asked = []

    def fake_inputboolean(prompt, default=None, **kw):
        asked.append((prompt, default))
        return True

    monkeypatch.setattr(inputboolean_mod, "inputboolean", fake_inputboolean)
    monkeypatch.setattr(echo_mod, "echo", lambda *a, **k: None)
    path = _write(5)
    try:
        echo_mod.echo_file(path, page_size=2)
    finally:
        os.unlink(path)
    assert len(asked) == 2, "one pause per full page of 2 lines in a 5-line file"
    assert all("More?" in p for p, _ in asked)
    assert all(d == "Y" for _, d in asked)


def test_answering_no_stops_the_file_early(monkeypatch):
    printed = []
    monkeypatch.setattr(inputboolean_mod, "inputboolean", lambda *a, **k: False)
    monkeypatch.setattr(echo_mod, "echo", lambda text="", **k: printed.append(text))
    path = _write(10)
    try:
        echo_mod.echo_file(path, page_size=2)
    finally:
        os.unlink(path)
    lines = [t for t in printed if t.startswith("line ")]
    assert lines == ["line 0\n", "line 1\n"], "answering N after the first page must stop there"


def test_no_paging_when_page_size_is_zero(monkeypatch):
    asked = []
    monkeypatch.setattr(inputboolean_mod, "inputboolean", lambda *a, **k: asked.append(1) or True)
    monkeypatch.setattr(echo_mod, "echo", lambda *a, **k: None)
    path = _write(6)
    try:
        echo_mod.echo_file(path, page_size=0)
    finally:
        os.unlink(path)
    assert asked == []


def test_page_size_zero_means_no_paging_and_does_not_divide_by_zero(monkeypatch):
    """Regression: page_size=0 reached the modulo and raised ZeroDivisionError. It means no paging."""
    monkeypatch.setattr(echo_mod, "echo", lambda *a, **k: None)
    path = _write(3)
    try:
        echo_mod.echo_file(path, page_size=0)
    finally:
        os.unlink(path)
