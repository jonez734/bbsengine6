"""The inbox adapter remains usable with older Bed client releases."""

import asyncio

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
