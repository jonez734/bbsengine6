"""The console member editor's moniker prompts pass a completemoniker completer.

Both prompts keep completerdelims="" semantics by not splitting on punctuation; the
completer itself is what this test pins.
"""

import importlib

import pytest

member_console = importlib.import_module("bbsengine6.console.member")
cm = importlib.import_module("bbsengine6.io.completemoniker")


class _Stop(Exception):
    """Raised by the stub to stop the editor after the prompt is captured."""


def _capture_prompts(monkeypatch):
    """Replace io.inputstring so each call's prompt and completer are recorded."""
    seen = []

    def fake_inputstring(prompt="", oldvalue="", *a, **kw):
        seen.append({"prompt": prompt, "completer": kw.get("completer")})
        raise _Stop()

    monkeypatch.setattr(member_console.io, "inputstring", fake_inputstring)
    return seen


def test_edit_loginid_or_moniker_prompt_has_completer(monkeypatch):
    seen = _capture_prompts(monkeypatch)
    lookup = object()  # stands in for the lookup connection

    class _Ctx:
        def __enter__(self):
            return lookup

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(member_console.database, "connect", lambda *a, **k: _Ctx())
    with pytest.raises(_Stop):
        member_console.edit(None, pool=object())
    # edit() opens its own prompt first; when no pool is given it stops after that prompt.
    assert seen, "edit() did not prompt"
    completer = seen[0]["completer"]
    assert isinstance(completer, cm.completemoniker)
    assert completer.conn is lookup
    assert completer.table == "engine.__member"
    assert completer.columns == ["loginid", "moniker"]


def test_member_moniker_field_prompt_has_completer(monkeypatch):
    """The 'M' field of the edit loop prompts for the moniker with a completer."""
    seen = _capture_prompts(monkeypatch)

    member = {"moniker": "alice", "loginid": "alice"}
    # The loop reads its key with io.inputchoice; answer M so the moniker field runs.
    monkeypatch.setattr(member_console.io, "inputchoice", lambda *a, **k: "M")
    monkeypatch.setattr(member_console, "render_member", lambda *a, **k: None)
    with pytest.raises(_Stop):
        member_console._edit(None, "edit", member, conn=None, pool=None)
    moniker_prompts = [s for s in seen if s["prompt"].startswith("moniker")]
    assert moniker_prompts, "moniker field did not prompt"
    completer = moniker_prompts[0]["completer"]
    assert isinstance(completer, cm.completemoniker)
    assert completer.table == "engine.__member"
    assert completer.columns == ["moniker"]
