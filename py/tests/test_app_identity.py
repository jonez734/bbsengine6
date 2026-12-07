"""App identities: each app owns a namespaced member (<app>:message) that humans cannot claim.

- ensure_app_identity creates the member once. A second call is a no-op.
- The app name must be a plain word and the identity must be namespaced; a flat name is refused.
- The identity is a real member row, so the message rate-limit foreign key accepts it.
"""

import pytest

from bbsengine6.member import lib as member_lib


def test_the_identity_moniker_is_namespaced_for_the_app():
    assert member_lib.app_identity_moniker("empyre") == "empyre:message"
    assert member_lib.app_identity_moniker("casino") == "casino:message"


def test_a_flat_or_empty_app_name_is_refused():
    for bad in ("", "empyre message", "Empyre:", "a:b"):
        with pytest.raises(ValueError):
            member_lib.app_identity_moniker(bad)


def test_ensure_creates_the_identity_once(monkeypatch):
    created = []
    present = set()
    monkeypatch.setattr(member_lib, "_identity_exists", lambda moniker, **k: moniker in present)

    def fake_register(args, moniker, **kwargs):
        created.append(moniker)
        present.add(moniker)
        return moniker

    monkeypatch.setattr(member_lib, "register_module_member", fake_register)
    assert member_lib.ensure_app_identity(None, "empyre") == "empyre:message"
    assert member_lib.ensure_app_identity(None, "empyre") == "empyre:message"
    assert created == ["empyre:message"]


def test_the_identity_is_not_claimable_by_a_human():
    with pytest.raises(ValueError):
        member_lib._validate_moniker_shape("empyre:message")
