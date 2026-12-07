"""Channel privacy: a channel is private by default. Its member list is visible to its members and to sysops only.
A public channel's list is visible to anyone."""

import pytest

from bbsengine6.services import channel as svc


def test_the_private_flag_is_recorded_on_the_channel_schema():
    from pathlib import Path

    sql = (Path(svc.__file__).resolve().parents[1] / "sql" / "channel.sql").read_text(encoding="utf-8")
    assert '"private" boolean not null default true' in sql


def test_a_sysop_always_sees_the_member_list():
    assert svc.can_list_members(channel={"private": True}, moniker="root", is_sysop=True, is_member=False) is True


def test_a_member_of_a_private_channel_sees_its_list():
    assert svc.can_list_members(channel={"private": True}, moniker="ada", is_sysop=False, is_member=True) is True


def test_a_non_member_of_a_private_channel_is_refused():
    assert svc.can_list_members(channel={"private": True}, moniker="bob", is_sysop=False, is_member=False) is False


def test_anyone_may_list_a_public_channel():
    assert svc.can_list_members(channel={"private": False}, moniker="bob", is_sysop=False, is_member=False) is True


def test_a_channel_with_no_private_value_defaults_to_private():
    assert svc.can_list_members(channel={}, moniker="bob", is_sysop=False, is_member=False) is False


def test_a_non_member_asking_for_a_private_list_gets_an_empty_list(monkeypatch):
    subs = svc._Subscriptions()
    subs.args = None
    monkeypatch.setattr(subs, "_channel_row", lambda name, **k: {"name": name, "private": True})
    monkeypatch.setattr(subs, "_list", lambda name, **k: ["ada", "cy"])
    monkeypatch.setattr(svc.member_module, "issysop", lambda args, moniker=None, **k: False)
    assert svc._Subscriptions.subscribers(subs, "empyre:news", viewer="bob") == []


def test_a_member_asking_for_a_private_list_gets_it(monkeypatch):
    subs = svc._Subscriptions()
    subs.args = None
    monkeypatch.setattr(subs, "_channel_row", lambda name, **k: {"name": name, "private": True})
    monkeypatch.setattr(subs, "_list", lambda name, **k: ["ada", "cy"])
    monkeypatch.setattr(svc.member_module, "issysop", lambda args, moniker=None, **k: False)
    assert svc._Subscriptions.subscribers(subs, "empyre:news", viewer="ada") == ["ada", "cy"]


def test_the_server_gets_the_full_list_without_a_viewer(monkeypatch):
    subs = svc._Subscriptions()
    subs.args = None
    monkeypatch.setattr(subs, "_list", lambda name, **k: ["ada", "cy"])
    assert svc._Subscriptions.subscribers(subs, "empyre:news") == ["ada", "cy"]
