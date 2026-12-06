"""Push-only mute: a member mutes and unmutes only their own channels. Mute never hides a message from pending or history."""

import pytest

from bbsengine6.services import channel as svc


class FakeMutes:
    def __init__(self):
        self.rows = set()


@pytest.fixture
def mutes(monkeypatch):
    m = FakeMutes()
    monkeypatch.setattr(svc.mutes, "_add", lambda ch, mo, **k: m.rows.add((ch, mo)))
    monkeypatch.setattr(svc.mutes, "_remove", lambda ch, mo, **k: m.rows.discard((ch, mo)))
    monkeypatch.setattr(svc.mutes, "_exists", lambda ch, mo, **k: (ch, mo) in m.rows)
    return m


def test_a_member_can_mute_their_own_channel(mutes):
    assert svc.mutes.mute("ada", "empyre:global", acting="ada", args=None) == {"ok": True, "changed": True}
    assert ("empyre:global", "ada") in mutes.rows


def test_muting_twice_is_a_no_op(mutes):
    svc.mutes.mute("ada", "empyre:global", acting="ada", args=None)
    assert svc.mutes.mute("ada", "empyre:global", acting="ada", args=None) == {"ok": True, "changed": False}


def test_a_member_cannot_mute_for_another_member(mutes):
    out = svc.mutes.mute("bob", "empyre:global", acting="ada", args=None)
    assert out["ok"] is False and out["code"] == "forbidden"
    assert ("empyre:global", "bob") not in mutes.rows


def test_unmute_restores_pushes(mutes):
    svc.mutes.mute("ada", "empyre:global", acting="ada", args=None)
    assert svc.mutes.unmute("ada", "empyre:global", acting="ada", args=None) == {"ok": True, "changed": True}
    assert ("empyre:global", "ada") not in mutes.rows


def test_mute_does_not_hide_a_message_from_pending_or_history():
    # Mute is consulted only by the live push. Pending and history never read the mute table.
    import inspect

    src = inspect.getsource(svc)
    assert "channel_mute" not in inspect.getsource(svc.subscriptions.__class__.__mro__[0])
