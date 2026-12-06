"""A restricted channel asks its subscribe authorities. With no answer it denies; a registered authority decides."""

from types import SimpleNamespace

from bbsengine6.services import channel as svc


def _service(channel):
    s = svc.ChannelService.__new__(svc.ChannelService)
    s.args = None
    s.get_channel = lambda name: channel
    return s


def test_a_restricted_channel_with_no_authority_denies(monkeypatch):
    monkeypatch.setattr(svc, "_subscribe_authorities", [])
    out = _service({"subscribe_restricted": True}).can_subscribe("empyre:global", "ada", is_sysop=False)
    assert out["allowed"] is False


def test_a_registered_authority_can_allow(monkeypatch):
    monkeypatch.setattr(svc, "_subscribe_authorities", [lambda name, moniker: True])
    out = _service({"subscribe_restricted": True}).can_subscribe("empyre:global", "ada", is_sysop=False)
    assert out["allowed"] is True


def test_a_registered_authority_can_refuse(monkeypatch):
    monkeypatch.setattr(svc, "_subscribe_authorities", [lambda name, moniker: False])
    out = _service({"subscribe_restricted": True}).can_subscribe("empyre:global", "ada", is_sysop=False)
    assert out["allowed"] is False


def test_an_open_channel_allows_anyone(monkeypatch):
    monkeypatch.setattr(svc, "_subscribe_authorities", [])
    assert _service({"subscribe_restricted": False}).can_subscribe("system:announcements", "ada", is_sysop=False)["allowed"] is True
