"""Stored channel subscriptions: a member subscribes and unsubscribes only themselves; subscribing twice is a no-op."""

import pytest

from bbsengine6.services import channel as svc


class FakeStore:
    """In-memory stand-in for engine.__channel_subscriber, keyed by (channel, moniker)."""

    def __init__(self):
        self.rows = set()

    def add(self, channel, moniker):
        self.rows.add((channel, moniker))

    def remove(self, channel, moniker):
        self.rows.discard((channel, moniker))

    def has(self, channel, moniker):
        return (channel, moniker) in self.rows


@pytest.fixture
def store(monkeypatch):
    s = FakeStore()
    monkeypatch.setattr(svc.subscriptions, "_add", lambda ch, m, **k: s.add(ch, m))
    monkeypatch.setattr(svc.subscriptions, "_remove", lambda ch, m, **k: s.remove(ch, m))
    monkeypatch.setattr(svc.subscriptions, "_exists", lambda ch, m, **k: s.has(ch, m))
    return s


def test_a_member_can_subscribe_themselves(store):
    assert svc.subscriptions.subscribe("ada", "empyre:global", acting="ada", args=None) == {"ok": True, "changed": True}
    assert store.has("empyre:global", "ada")


def test_subscribing_twice_is_a_no_op(store):
    svc.subscriptions.subscribe("ada", "empyre:global", acting="ada", args=None)
    again = svc.subscriptions.subscribe("ada", "empyre:global", acting="ada", args=None)
    assert again == {"ok": True, "changed": False}


def test_a_member_cannot_subscribe_another_member(store):
    out = svc.subscriptions.subscribe("bob", "empyre:global", acting="ada", args=None)
    assert out["ok"] is False and out["code"] == "forbidden"
    assert not store.has("empyre:global", "bob")


def test_a_member_can_unsubscribe_themselves(store):
    store.add("empyre:global", "ada")
    assert svc.subscriptions.unsubscribe("ada", "empyre:global", acting="ada", args=None) == {"ok": True, "changed": True}
    assert not store.has("empyre:global", "ada")


def test_a_member_cannot_unsubscribe_another_member(store):
    store.add("empyre:global", "bob")
    out = svc.subscriptions.unsubscribe("bob", "empyre:global", acting="ada", args=None)
    assert out["ok"] is False and out["code"] == "forbidden"
    assert store.has("empyre:global", "bob")


def test_unsubscribing_when_not_subscribed_is_a_no_op(store):
    assert svc.subscriptions.unsubscribe("ada", "empyre:global", acting="ada", args=None) == {"ok": True, "changed": False}
