"""echo_file drives the pager: it reads keys with getch, shows help, erases the prompt after each key, and never uses
inputboolean. The terminal is faked here, so the tests need no real terminal."""

import importlib
import inspect
import os
import tempfile

echo_mod = importlib.import_module("bbsengine6.io.echo")
pager = importlib.import_module("bbsengine6.io.pager")


def _write(n):
    fd, path = tempfile.mkstemp(suffix=".txt")
    with os.fdopen(fd, "w") as f:
        f.write("".join(f"line {i}\n" for i in range(n)))
    return path


def _run(monkeypatch, n, page_size, keys):
    keys = list(keys)
    printed, prompts, erases = [], [], []
    monkeypatch.setattr(echo_mod, "echo", lambda text="", **k: printed.append(text))
    monkeypatch.setattr(echo_mod, "_pager_getch", lambda: keys.pop(0) if keys else "q", raising=False)
    monkeypatch.setattr(echo_mod, "_pager_prompt", lambda text: prompts.append(text), raising=False)
    monkeypatch.setattr(echo_mod, "_pager_erase", lambda: erases.append(1), raising=False)
    path = _write(n)
    try:
        echo_mod.echo_file(path, page_size=page_size)
    finally:
        os.unlink(path)
    shown = [t.rstrip("\n") for t in printed if isinstance(t, str) and t.startswith("line ")]
    return shown, prompts, erases, printed


def test_space_shows_the_next_page(monkeypatch):
    shown, prompts, _, _ = _run(monkeypatch, 5, 2, [" ", " "])
    assert len(shown) == 5


def test_enter_shows_one_line(monkeypatch):
    shown, _, _, _ = _run(monkeypatch, 5, 2, ["KEY_ENTER", "q"])
    assert shown == ["line 0", "line 1", "line 2"]


def test_q_stops_early(monkeypatch):
    shown, _, _, _ = _run(monkeypatch, 10, 2, ["q"])
    assert shown == ["line 0", "line 1"]


def test_question_mark_and_f1_show_help_without_advancing(monkeypatch):
    shown, prompts, _, printed = _run(monkeypatch, 4, 2, ["?", "KEY_F1", " ", "q"])
    assert pager.HELP_TEXT in printed
    assert len(shown) == 4


def test_the_prompt_is_erased_after_every_key(monkeypatch):
    """Each key read is followed by an erase. Four lines, page of 2: enter then space, and the file ends with no
    further prompt, so two keys are read and two prompts erased."""
    _, prompts, erases, _ = _run(monkeypatch, 4, 2, ["KEY_ENTER", " ", "q"])
    assert len(prompts) == 2
    assert len(erases) == 2


def test_timeouts_are_ignored(monkeypatch):
    shown, _, _, _ = _run(monkeypatch, 4, 2, [None, None, " ", "q"])
    assert len(shown) == 4


def test_no_paging_when_page_size_is_zero(monkeypatch):
    shown, prompts, erases, _ = _run(monkeypatch, 6, 0, [])
    assert len(shown) == 6
    assert prompts == [] and erases == []


def test_echo_file_does_not_use_inputboolean():
    src = inspect.getsource(echo_mod.echo_file)
    assert "inputboolean" not in src
    assert "input(" not in src
