"""Synchronous adapter for the authenticated Bed message client.

The inbox UI depends only on ``list_pending`` and ``commit``. This adapter
bridges those methods to Bed's async WebSocket client while respecting the
Lettered Olive host loop when one is supplied.
"""

from __future__ import annotations

import inspect
from typing import Any, Dict, List, Optional


class SyncMessageClient:
    """Sync inbox protocol over :class:`BedMessageServiceClient`."""

    def __init__(self, args: Any, bedsession: Any = None) -> None:
        from bed.client import BedMessageServiceClient, get_bed_connection
        from bed.tools import _token

        self.args = args
        self.bedsession = bedsession
        self.connection = (
            getattr(bedsession, "bed", None) if bedsession is not None else None
        ) or get_bed_connection(args)
        token_file = getattr(args, "token_file", None)
        token = getattr(args, "_bed_token", "") or (
            _token.read_token_file(token_file) if token_file else ""
        )
        self.client = BedMessageServiceClient(
            self.connection,
            token=token or "",
            token_file=token_file,
            owner=False,
        )

    def _run(self, factory):
        if self.bedsession is not None:
            runner = getattr(self.bedsession, "run_async", None)
            if not callable(runner):
                raise RuntimeError("host BedSession has no run_async runner")
            return runner(factory())
        from bed.client.connection import run_with_connection

        return run_with_connection(self.connection, factory)

    def list_pending(self, moniker: str) -> Dict[str, Any]:
        """Read all pending pages, with a defensive upper bound."""
        messages: List[Dict[str, Any]] = []
        before: Optional[list] = None
        list_pending = self.client.list_pending
        try:
            parameters = inspect.signature(list_pending).parameters
            paginated = (
                ("limit" in parameters and "before" in parameters)
                or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values())
            )
        except (TypeError, ValueError):
            paginated = False
        for _page in range(10):
            if paginated:
                result = self._run(
                    lambda: list_pending(moniker, limit=100, before=before)
                )
            else:
                # Compatibility with Bed clients installed before the pending
                # API exposed limit/cursor arguments. Those clients return one
                # bounded page; there is no cursor to follow.
                result = self._run(lambda: list_pending(moniker))
            if not isinstance(result, dict) or result.get("ok") is not True:
                return result if isinstance(result, dict) else {
                    "ok": False,
                    "code": "invalid_response",
                    "message": "Bed returned an invalid pending-message response",
                    "messages": [],
                }
            page = result.get("messages") or []
            messages.extend(row for row in page if isinstance(row, dict))
            cursor = result.get("next_cursor")
            if not paginated or not cursor or len(page) == 0:
                break
            before = list(cursor)
        return {"ok": True, "messages": messages}

    def commit(self, *, moniker: str, batch_id: str, operations: list) -> Dict[str, Any]:
        commit = getattr(self.client, "commit", None)
        if callable(commit):
            result = self._run(
                lambda: commit(
                    moniker=moniker, batch_id=batch_id, operations=operations
                )
            )
        else:
            # A newer Bed server can be used with an older Bed client package
            # if its authenticated wire helper exists.
            send_authed = getattr(self.client, "_send_authed", None)
            if not callable(send_authed):
                return {
                    "ok": False,
                    "code": "unsupported_protocol",
                    "message": "installed Bed client cannot send atomic message batches; update Bed",
                }
            result = self._run(
                lambda: send_authed(
                    {
                        "type": "message_commit",
                        "moniker": moniker,
                        "batch_id": batch_id,
                        "operations": operations,
                    }
                )
            )
        return result if isinstance(result, dict) else {
            "ok": False,
            "code": "invalid_response",
            "message": "Bed returned an invalid message commit response",
        }


def make_sync_client(args: Any, bedsession: Any = None) -> SyncMessageClient:
    """Create the inbox transport adapter without importing Bed at package load."""
    return SyncMessageClient(args, bedsession)


__all__ = ["SyncMessageClient", "make_sync_client"]
