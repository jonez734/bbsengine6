"""The inbox adapter remains usable with older Bed client releases."""

import asyncio
import os
import time
from datetime import datetime

import pytest

from bbsengine6.message.transport import SyncMessageClient

pytestmark = pytest.mark.unit


class LegacyBedClient:
    def __init__(self):
        self.sent = []

    async def list_pending(self, moniker=None):
        return {"ok": True, "messages": [{"id": 4, "sender_moniker": "bob"}]}

    async def _send_authed(self, request):
        self.sent.append(request)
        return {"ok": True, "batch_id": request["batch_id"]}


def adapter(client):
    instance = object.__new__(SyncMessageClient)
    instance.client = client
    instance._run = lambda factory: asyncio.run(factory())
    return instance


def test_legacy_bed_list_pending_signature_needs_no_pagination_kwargs():
    client = LegacyBedClient()
    inbox_client = adapter(client)

    result = inbox_client.list_pending("alice")

    assert result["ok"] is True
    assert result["messages"] == [{"id": 4, "sender_moniker": "bob"}]


def test_pending_timestamps_become_local_aware_datetimes_and_cursor_stays_wire_form():
    class TimestampBedClient:
        def __init__(self):
            self.before_values = []

        async def list_pending(self, moniker=None, *, limit=100, before=None):
            self.before_values.append(before)
            if before is None:
                return {
                    "ok": True,
                    "messages": [
                        {
                            "id": 4,
                            "datestamp": "2026-12-09T09:33:23.695080-05:00",
                            "datedelivered": "2026-12-09T14:40:00+00:00",
                            "dateread": None,
                        }
                    ],
                    "next_cursor": ["2026-12-09T09:33:23.695080-05:00", 4],
                }
            return {"ok": True, "messages": [], "next_cursor": None}

    previous_tz = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    try:
        client = TimestampBedClient()
        result = adapter(client).list_pending("alice")
    finally:
        if previous_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = previous_tz
        time.tzset()

    assert result["ok"] is True
    message = result["messages"][0]
    assert isinstance(message["datestamp"], datetime)
    assert message["datestamp"].tzname() == "EST"
    assert message["datestamp"].isoformat() == "2026-12-09T09:33:23.695080-05:00"
    assert isinstance(message["datedelivered"], datetime)
    assert message["datedelivered"].tzname() == "EST"
    assert message["dateread"] is None
    assert client.before_values == [None, ["2026-12-09T09:33:23.695080-05:00", 4]]


@pytest.mark.parametrize("value", ["not-a-timestamp", "2026-12-09T09:33:23"])
def test_pending_rejects_malformed_or_naive_timestamps(value):
    class InvalidTimestampBedClient:
        async def list_pending(self, moniker=None):
            return {"ok": True, "messages": [{"id": 4, "datestamp": value}]}

    result = adapter(InvalidTimestampBedClient()).list_pending("alice")

    assert result["ok"] is False
    assert result["code"] == "invalid_response"
    assert result["messages"] == []


def test_legacy_bed_client_uses_authenticated_wire_for_batch_if_available():
    client = LegacyBedClient()
    inbox_client = adapter(client)
    operations = [{"op": "mark_read", "message_id": 4}]

    result = inbox_client.commit(moniker="alice", batch_id="b-1", operations=operations)

    assert result["ok"] is True
    assert client.sent == [
        {
            "type": "message_commit",
            "moniker": "alice",
            "batch_id": "b-1",
            "operations": operations,
        }
    ]
