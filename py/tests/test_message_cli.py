"""Bed auth and inbox bridge used by Bed's existing `message` command."""

from pathlib import Path
from unittest.mock import patch

import pytest

from bbsengine6.message import cli

pytestmark = pytest.mark.unit


def test_bbsengine6_does_not_install_a_conflicting_msg_console_script():
    project = Path(__file__).parents[1] / "pyproject.toml"
    assert "msg =" not in project.read_text()


def test_valid_stored_token_is_reused_without_prompt(monkeypatch):
    args = type("Args", (), {})()
    monkeypatch.setattr(cli, "_stored_token", lambda *a: ("/token", "valid"))
    monkeypatch.setattr(
        cli,
        "_reconnect",
        lambda *_a: {"ok": True, "token": "valid", "moniker": "alice", "is_sysop": True},
    )
    with patch.object(cli, "_prompt_for_auth") as prompt:
        assert cli._authenticate_cli(args, program="message") == ("alice", "valid", True)
    prompt.assert_not_called()
    assert args._session_moniker == "alice"
    assert args._bed_token == "valid"


@pytest.mark.parametrize("stored", [("/token", ""), ("/token", "expired")])
def test_missing_or_invalid_token_prompts_through_bed(monkeypatch, stored):
    args = type("Args", (), {})()
    monkeypatch.setattr(cli, "_stored_token", lambda *a: stored)
    if stored[1]:
        monkeypatch.setattr(
            cli,
            "_reconnect",
            lambda *_a: {"ok": False, "code": "token_expired", "message": "Token has expired"},
        )
    monkeypatch.setattr(cli, "_prompt_for_auth", lambda *_a, **_kw: ("jam", "fresh", True))

    assert cli._authenticate_cli(args, program="message") == ("jam", "fresh", True)


def test_bed_unavailable_does_not_prompt(monkeypatch):
    args = type("Args", (), {})()
    monkeypatch.setattr(cli, "_stored_token", lambda *a: ("/token", "valid"))
    monkeypatch.setattr(
        cli,
        "_reconnect",
        lambda *_a: {"ok": False, "code": "bed_unavailable", "message": "offline"},
    )
    with patch.object(cli, "_prompt_for_auth") as prompt:
        assert cli._authenticate_cli(args, program="message") is None
    prompt.assert_not_called()


def test_prompt_uses_bed_shared_authenticator(monkeypatch):
    import bed.tools.authenticate as bed_auth
    from bed.tools import _token as bed_token

    args = type("Args", (), {"debug": False, "token_file": None, "account": None})()
    bed_args = cli._bed_args(args)
    monkeypatch.setattr(bed_auth, "token_directory", lambda _args: "/run/user/test")
    monkeypatch.setattr(
        bed_auth,
        "authenticate_status",
        lambda **kw: ("ok", "fresh", "jam"),
        raising=False,
    )
    monkeypatch.setattr(cli, "_stored_token", lambda *_a: ("/run/user/test/bed.token", "fresh"))
    monkeypatch.setattr(
        cli,
        "_reconnect",
        lambda *_a: {"ok": True, "token": "fresh", "moniker": "jam", "is_sysop": True},
    )
    stored = []
    monkeypatch.setattr(cli, "_store_token", lambda path, token: stored.append((path, token)))

    result = cli._prompt_for_auth(args, bed_args, bed_auth, bed_token, program="message")

    assert result == ("jam", "fresh", True)
    assert stored[-1] == ("/run/user/test/bed.token", "fresh")
    assert args._session_is_sysop is True


def test_prompt_falls_back_to_legacy_bed_authenticate(monkeypatch):
    import bed.tools.authenticate as bed_auth
    from bed.tools import _token as bed_token

    args = type("Args", (), {"debug": False, "token_file": None, "account": None})()
    bed_args = cli._bed_args(args)
    prompts = []
    monkeypatch.setattr(bed_auth, "token_directory", lambda _args: "/run/user/test")
    monkeypatch.setattr(bed_auth, "authenticate_status", None, raising=False)
    monkeypatch.setattr(
        bed_auth,
        "authenticate",
        lambda **kw: prompts.append(kw) or ("jam", "fresh"),
    )
    monkeypatch.setattr(cli, "_stored_token", lambda *_a: ("/run/user/test/bed.token", "fresh"))
    monkeypatch.setattr(
        cli,
        "_reconnect",
        lambda *_a: {"ok": True, "token": "fresh", "moniker": "jam", "is_sysop": False},
    )
    monkeypatch.setattr(cli, "_store_token", lambda *_a: None)

    result = cli._prompt_for_auth(args, bed_args, bed_auth, bed_token, program="message")

    assert result == ("jam", "fresh", False)
    assert prompts[0]["title"] == "message auth"
    assert prompts[0]["store_token"] is True


def test_authenticated_message_inbox_uses_shared_ui(monkeypatch):
    args = type("Args", (), {"_session_moniker": "jam", "_session_is_sysop": True})()
    client = object()
    calls = []
    monkeypatch.setattr("bbsengine6.message.transport.make_sync_client", lambda _args: client)
    monkeypatch.setattr(cli, "run_inbox", lambda *a, **kw: calls.append((a, kw)) or True)

    assert cli.run_inbox_cli(args, authenticated=True, moniker="jam") is True
    assert calls[0][0][:2] == (client, "jam")
    assert calls[0][1]["is_sysop"] is True
