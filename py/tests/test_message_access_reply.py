"""access(op="reply"): a member may reply only as themselves; a sysop may reply as anyone."""

import argparse
from types import SimpleNamespace

from bbsengine6.message import access

ARGS = argparse.Namespace(debug=False)


def _session(moniker, sysop=False):
    return SimpleNamespace(moniker=moniker, is_sysop=sysop)


def test_a_member_may_reply_as_themselves():
    assert access(ARGS, "reply", session=_session("ada"), message={"sender": "ada"}) is True


def test_a_member_may_not_reply_as_someone_else():
    assert access(ARGS, "reply", session=_session("ada"), message={"sender": "bob"}) is False


def test_a_reply_with_no_sender_is_denied_for_a_member():
    assert access(ARGS, "reply", session=_session("ada"), message={}) is False


def test_a_sysop_may_reply_as_anyone():
    assert access(ARGS, "reply", session=_session("root", sysop=True), message={"sender": "bob"}) is True


def test_an_unbound_session_is_denied():
    assert access(ARGS, "reply", session=None, message={"sender": "ada"}) is False
