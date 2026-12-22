"""The inbox's pending-page DAL mapping includes reply controls."""

import pytest

import bbsengine6.message.dal.messages as dal_messages


@pytest.mark.unit
def test_pending_page_maps_reply_metadata_columns(monkeypatch):
    row = (
        42,
        "member:direct",
        "bob",
        "reply to this",
        None,
        "ROUTINE",
        None,
        None,
        "2026-12-01T00:00:00Z",
        "pending",
        None,
        None,
        True,
        [{"key": "yes", "label": "Yes", "aliases": ["y"]}],
    )

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, *_args):
            return None

        def fetchall(self):
            return [row]

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return Cursor()

    monkeypatch.setattr(dal_messages, "_connect_ctx", lambda *a, **k: Connection())
    messages = dal_messages.list_pending_page(None, "alice", 10)

    assert messages[0]["reply_required"] is True
    assert messages[0]["reply_options"] == row[13]
