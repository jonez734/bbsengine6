from argparse import Namespace
from types import SimpleNamespace

import pytest

from bbsengine6.message import access


ARGS = Namespace(debug=False)


def session(moniker="alice", is_sysop=False):
    return SimpleNamespace(moniker=moniker, is_sysop=is_sysop)


def batch(*operations, moniker="alice"):
    return {"moniker": moniker, "operations": list(operations)}


@pytest.mark.unit
def test_member_can_stage_self_read_and_delivered_updates():
    assert access(
        ARGS,
        "commit",
        session=session(),
        message=batch(
            {"op": "mark_read", "message_id": 1},
            {"op": "mark_delivered", "message_id": 2},
        ),
    )


@pytest.mark.unit
def test_member_cannot_target_another_member_for_status_updates():
    assert not access(
        ARGS,
        "commit",
        session=session(),
        message=batch({"op": "mark_read", "message_id": 1, "moniker": "bob"}),
    )


@pytest.mark.unit
def test_non_sysop_cannot_stage_admin_mutations_or_broadcast():
    for operation in (
        {"op": "expunge", "message_id": 1},
        {"op": "register_type", "type_name": "x"},
        {"op": "send", "recipients": ["@everyone"], "content": "hi"},
    ):
        assert not access(ARGS, "commit", session=session(), message=batch(operation))


@pytest.mark.unit
def test_sysop_can_stage_admin_operations():
    assert access(
        ARGS,
        "commit",
        session=session("root", True),
        message=batch(
            {"op": "expunge", "message_id": 1},
            {"op": "register_type", "type_name": "notice"},
            {"op": "mark_read", "message_id": 2, "moniker": "alice"},
        ),
    )


@pytest.mark.unit
def test_batch_rejects_malformed_and_unknown_operations():
    assert not access(ARGS, "commit", session=session(), message={"operations": []})
    assert not access(
        ARGS,
        "commit",
        session=session(),
        message=batch({"op": "drop_table"}),
    )


@pytest.mark.unit
def test_unbound_session_cannot_commit():
    assert not access(ARGS, "commit", session=None, message=batch({"op": "mark_read", "message_id": 1}))
