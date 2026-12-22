from __future__ import annotations

from argparse import Namespace
from datetime import datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo

import pytest

from bbsengine6.message import inbox
from bbsengine6.message.inbox import InboxWorkspace, run_inbox
from bbsengine6.module import check as check_module


class FakeClient:
    def __init__(self, result=None, messages=None):
        self.result = result
        self.messages = messages or []
        self.calls = []
        self.list_calls = []

    def list_pending(self, moniker):
        self.list_calls.append(moniker)
        return {"ok": True, "messages": self.messages}

    def commit(self, *, moniker, batch_id, operations):
        self.calls.append((moniker, batch_id, operations))
        return self.result


@pytest.mark.unit
def test_inbox_is_a_valid_engine_module():
    assert check_module(Namespace(debug=False), "bbsengine6.message.inbox") is True


@pytest.mark.unit
def test_stage_copies_operation_and_tracks_latest_status():
    workspace = InboxWorkspace(
        "alice", messages=[{"id": 7, "status": "pending"}]
    )
    op = {"op": "mark_read", "message_id": 7, "extra": {"v": [1]}}
    workspace.stage(op)
    op["extra"]["v"].append(2)

    assert workspace.dirty is True
    assert workspace.operations[0]["extra"]["v"] == [1]
    assert workspace.staged_status(7) == "read"

    workspace.stage({"op": "mark_delivered", "message_id": 7})
    assert workspace.staged_status(7) == "delivered"


@pytest.mark.unit
def test_stage_rejects_unknown_mutation():
    workspace = InboxWorkspace("alice")
    try:
        workspace.stage({"op": "drop_database"})
    except ValueError as exc:
        assert "unsupported" in str(exc)
    else:
        raise AssertionError("unknown mutation was accepted")


@pytest.mark.unit
def test_stage_rejects_non_json_values_before_any_commit_attempt():
    for bad_value in (object(), ("bob",), {1: "bad key"}, float("nan")):
        workspace = InboxWorkspace("alice")
        with pytest.raises(ValueError, match="JSON values"):
            workspace.stage({"op": "send", "recipients": ["bob"], "content": bad_value})
        assert workspace.dirty is False


@pytest.mark.unit
def test_commit_revalidates_mutated_workspace_before_network_call():
    workspace = InboxWorkspace("alice")
    workspace.stage({"op": "mark_read", "message_id": 7})
    workspace.operations[0]["extra"] = ("not", "json")
    client = FakeClient({"ok": True})

    result = workspace.commit(client)

    assert result["ok"] is False
    assert result["code"] == "invalid_operation_payload"
    assert result["uncertain"] is False
    assert client.calls == []


@pytest.mark.unit
def test_commit_success_clears_work_and_rotates_batch_id():
    workspace = InboxWorkspace("alice")
    workspace.stage({"op": "mark_read", "message_id": 7})
    first_batch = workspace.batch_id
    client = FakeClient({"ok": True, "results": [{"ok": True}]})

    result = workspace.commit(client)

    assert result["ok"] is True
    assert client.calls == [
        ("alice", first_batch, [{"op": "mark_read", "message_id": 7}])
    ]
    assert workspace.dirty is False
    assert workspace.batch_id != first_batch


@pytest.mark.unit
def test_failed_commit_retains_same_batch_and_operations_for_retry():
    workspace = InboxWorkspace("alice")
    workspace.stage({"op": "send", "recipients": ["bob"], "content": "hi"})
    batch = workspace.batch_id
    operation = workspace.operations[0].copy()
    client = FakeClient({"ok": False, "code": "forbidden"})

    result = workspace.commit(client)

    assert result["ok"] is False
    assert workspace.batch_id == batch
    assert workspace.operations == [operation]
    assert workspace.dirty is True


@pytest.mark.unit
def test_uncertain_commit_requires_identical_retry_before_edit_or_discard():
    workspace = InboxWorkspace("alice")
    workspace.stage({"op": "send", "recipients": ["bob"], "content": "hi"})
    client = FakeClient({"ok": False, "code": "bed_unavailable", "uncertain": True})
    first_batch = workspace.batch_id
    first_operations = [dict(op) for op in workspace.operations]

    assert workspace.commit(client)["uncertain"] is True
    assert workspace.commit_uncertain is True
    with pytest.raises(RuntimeError, match="outcome is unknown"):
        workspace.stage({"op": "mark_read", "message_id": 7})
    with pytest.raises(RuntimeError, match="outcome is unknown"):
        workspace.discard()

    client.result = {"ok": True, "replayed": True}
    assert workspace.commit(client)["ok"] is True
    assert client.calls == [
        ("alice", first_batch, first_operations),
        ("alice", first_batch, first_operations),
    ]
    assert workspace.commit_uncertain is False
    assert workspace.dirty is False


@pytest.mark.unit
def test_keyboard_interrupt_during_commit_keeps_exact_retry_batch():
    class InterruptOnceClient(FakeClient):
        def __init__(self):
            super().__init__({"ok": True, "replayed": True})
            self.interrupt = True

        def commit(self, *, moniker, batch_id, operations):
            self.calls.append((moniker, batch_id, operations))
            if self.interrupt:
                self.interrupt = False
                raise KeyboardInterrupt
            return self.result

    workspace = InboxWorkspace("alice")
    workspace.stage({"op": "send", "recipients": ["bob"], "content": "hi"})
    client = InterruptOnceClient()
    batch = workspace.batch_id
    operations = [dict(operation) for operation in workspace.operations]

    with pytest.raises(KeyboardInterrupt):
        workspace.commit(client)
    assert workspace.commit_uncertain is True
    assert workspace.commit(client)["ok"] is True
    assert client.calls == [
        ("alice", batch, operations),
        ("alice", batch, operations),
    ]


@pytest.mark.unit
def test_interrupted_inbox_retains_uncertain_batch_for_same_process_retry(monkeypatch):
    class SequenceClient(FakeClient):
        def __init__(self):
            super().__init__(messages=[{"id": 7, "status": "pending"}])
            self.results = [
                {"ok": False, "code": "bed_unavailable"},
                {"ok": True, "replayed": True},
            ]

        def commit(self, *, moniker, batch_id, operations):
            self.calls.append((moniker, batch_id, operations))
            return self.results.pop(0)

    client = SequenceClient()
    inputs = iter(["read 7", "save", "<interrupt>", "<eof>"])

    def interrupt_after_unknown_save(*_args, **_kwargs):
        value = next(inputs)
        if value == "<interrupt>":
            raise KeyboardInterrupt
        if value == "<eof>":
            raise EOFError
        return value

    monkeypatch.setattr(inbox.io, "inputstring", interrupt_after_unknown_save)
    monkeypatch.setattr(inbox.io, "inputchoice", lambda *a, **k: "R")
    monkeypatch.setattr(inbox.io, "echo", lambda *a, **k: None)

    assert run_inbox(client, "alice") is False
    monkeypatch.setattr(inbox.io, "inputstring", lambda *a, **k: "quit")
    assert run_inbox(client, "alice") is True
    assert len(client.calls) == 2
    assert client.calls[0] == client.calls[1]
    assert "alice" not in inbox._UNCERTAIN_WORKSPACES


@pytest.mark.unit
def test_discard_clears_changes_and_rotates_batch_id():
    workspace = InboxWorkspace("alice")
    workspace.stage({"op": "expunge", "message_id": 9})
    batch = workspace.batch_id

    workspace.discard()

    assert workspace.operations == []
    assert workspace.dirty is False
    assert workspace.batch_id != batch


@pytest.mark.unit
def test_unstage_removes_only_the_selected_operation():
    workspace = InboxWorkspace("alice")
    workspace.stage({"op": "mark_read", "message_id": 7})
    workspace.stage({"op": "mark_delivered", "message_id": 8})

    removed = workspace.unstage(1)

    assert removed == {"op": "mark_read", "message_id": 7}
    assert workspace.operations == [{"op": "mark_delivered", "message_id": 8}]


@pytest.mark.unit
def test_normal_exit_saves_staged_change_once(monkeypatch):
    client = FakeClient(
        {"ok": True, "results": [{"op": "mark_read", "ok": True}]},
        messages=[{"id": 7, "sender_moniker": "bob", "content": "hello", "status": "pending"}],
    )
    inputs = iter(["read 7", "quit"])
    monkeypatch.setattr(inbox.io, "inputstring", lambda *a, **k: next(inputs))
    monkeypatch.setattr(inbox.io, "inputchoice", lambda *a, **k: "S")
    monkeypatch.setattr(inbox.io, "echo", lambda *a, **k: None)

    assert run_inbox(client, "alice") is True
    assert client.list_calls == ["alice"]
    assert len(client.calls) == 1
    assert client.calls[0][0] == "alice"
    assert client.calls[0][2] == [
        {"op": "mark_read", "message_id": 7, "moniker": "alice"}
    ]


@pytest.mark.unit
def test_menu_next_uses_full_string_commands_in_line_mode(monkeypatch):
    client = FakeClient(
        {"ok": True},
        messages=[{"id": 7, "sender_moniker": "bob", "content": "hello", "status": "pending"}],
    )
    inputs = iter(["r 7", "quit"])
    prompts = []
    decisions = []
    real_read_menu = inbox.read_menu

    def capture_read_menu(prompt, spec, **kwargs):
        prompts.append((prompt, tuple(option.letter for option in spec), kwargs))
        return real_read_menu(prompt, spec, **kwargs)

    def inputstring(prompt, *args, **kwargs):
        return next(inputs)

    def inputchoice(prompt, choices, **kwargs):
        decisions.append((choices, kwargs.get("default")))
        return "S"

    monkeypatch.setattr(inbox, "read_menu", capture_read_menu)
    monkeypatch.setattr(inbox.io, "inputstring", inputstring)
    monkeypatch.setattr(inbox.io, "inputchoice", inputchoice)
    monkeypatch.setattr(inbox.io, "echo", lambda *a, **k: None)

    assert run_inbox(client, "alice") is True

    assert prompts[0][0] == "inbox> "
    assert prompts[0][1] == (
        "read", "reply", "send", "send-as", "delivered", "expunge", "type",
        "unstage", "refresh", "save", "discard", "quit", "help",
    )
    assert prompts[0][2]["mode"] == "line"
    assert "?" in next(option.aliases for option in inbox._menu_options() if option.letter == "help")
    assert client.calls[0][2] == [
        {"op": "mark_read", "message_id": 7, "moniker": "alice"}
    ]
    assert decisions == [("SDC", "C")]


@pytest.mark.unit
def test_sysop_menu_options_are_hidden_for_non_sysops():
    from bbsengine6.menu_next import visible_options

    spec = inbox._menu_options()
    regular = visible_options(spec, Namespace(is_sysop=False))
    sysop = visible_options(spec, Namespace(is_sysop=True))

    regular_names = {option.letter for option in regular}
    sysop_names = {option.letter for option in sysop}
    assert not {"send-as", "expunge", "type"} & regular_names
    assert {"send-as", "expunge", "type"} <= sysop_names


@pytest.mark.unit
@pytest.mark.parametrize("help_command", ["help", "?", "KEY_HELP", "KEY_F1"])
def test_help_strings_show_the_same_help_without_staging(help_command, monkeypatch):
    client = FakeClient(messages=[{"id": 7, "status": "pending"}])
    inputs = iter([help_command, "quit"])
    output = []
    monkeypatch.setattr(inbox.io, "inputstring", lambda *a, **k: next(inputs))
    monkeypatch.setattr(inbox.io, "echo", lambda value, *a, **k: output.append(str(value)))

    assert run_inbox(client, "alice") is True

    assert any("Inbox commands:" in line for line in output)
    assert client.calls == []


@pytest.mark.unit
def test_f1_help_callback_is_passed_to_the_line_reader(monkeypatch):
    client = FakeClient(messages=[{"id": 7, "status": "pending"}])
    output = []

    def inputstring(_prompt, *args, **kwargs):
        # inputstring calls this synchronously for F1; getch publishes that key
        # under the event name KEY_HELP while retaining KEY_F1 for the reader.
        callback = kwargs.get("help")
        assert callable(callback)
        assert "Inbox commands:" in callback()
        return "quit"

    monkeypatch.setattr(inbox.io, "inputstring", inputstring)
    monkeypatch.setattr(inbox.io, "echo", lambda value, *a, **k: output.append(str(value)))

    assert run_inbox(client, "alice") is True
    assert client.calls == []


@pytest.mark.unit
def test_run_inbox_initializes_and_restores_bottombar_when_unowned(monkeypatch):
    calls = []
    monkeypatch.setattr(inbox.bottombar, "is_initialized", lambda: False)
    monkeypatch.setattr(inbox.bottombar, "init", lambda: calls.append("init"))
    monkeypatch.setattr(inbox.bottombar, "shutdown", lambda: calls.append("shutdown"))
    monkeypatch.setattr(inbox.io, "inputstring", lambda *a, **k: "quit")
    monkeypatch.setattr(inbox.io, "echo", lambda *a, **k: None)

    assert run_inbox(FakeClient(), "alice") is True
    assert calls == ["init", "shutdown"]


@pytest.mark.unit
def test_run_inbox_leaves_host_owned_bottombar_alone(monkeypatch):
    calls = []
    monkeypatch.setattr(inbox.bottombar, "is_initialized", lambda: True)
    monkeypatch.setattr(inbox.bottombar, "init", lambda: calls.append("init"))
    monkeypatch.setattr(inbox.bottombar, "shutdown", lambda: calls.append("shutdown"))
    monkeypatch.setattr(inbox.io, "inputstring", lambda *a, **k: "quit")
    monkeypatch.setattr(inbox.io, "echo", lambda *a, **k: None)

    assert run_inbox(FakeClient(), "alice") is True
    assert calls == []


@pytest.mark.unit
def test_discard_exit_never_calls_commit(monkeypatch):
    client = FakeClient(messages=[{"id": 7, "status": "pending"}])
    inputs = iter(["read 7", "quit"])
    monkeypatch.setattr(inbox.io, "inputstring", lambda *a, **k: next(inputs))
    monkeypatch.setattr(inbox.io, "inputchoice", lambda *a, **k: "D")
    monkeypatch.setattr(inbox.io, "echo", lambda *a, **k: None)

    assert run_inbox(client, "alice") is True
    assert client.calls == []


@pytest.mark.unit
def test_cancel_save_prompt_returns_to_inbox(monkeypatch):
    client = FakeClient(messages=[{"id": 7, "status": "pending"}])
    inputs = iter(["read 7", "quit", "quit"])
    decisions = iter(["C", "D"])
    monkeypatch.setattr(inbox.io, "inputstring", lambda *a, **k: next(inputs))
    monkeypatch.setattr(inbox.io, "inputchoice", lambda *a, **k: next(decisions))
    monkeypatch.setattr(inbox.io, "echo", lambda *a, **k: None)

    assert run_inbox(client, "alice") is True
    assert client.calls == []


@pytest.mark.unit
def test_sysop_only_ui_mutations_are_staged_with_targets():
    workspace = InboxWorkspace("ops")
    assert inbox._stage_command(workspace, ["delivered", "7", "alice"], True) == "continue"
    assert inbox._stage_command(workspace, ["send-as", "ops", "alice", "notice"], True) == "continue"
    assert workspace.operations == [
        {"op": "mark_delivered", "message_id": 7, "moniker": "alice"},
        {
            "op": "send",
            "recipients": ["alice"],
            "content": "notice",
            "channel": "member:direct",
            "urgency": "ROUTINE",
            "sender": "ops",
        },
    ]


@pytest.mark.unit
def test_display_uses_timezone_abbreviation_from_datetime(monkeypatch):
    output = []
    workspace = InboxWorkspace(
        "alice",
        messages=[
            {
                "id": 7,
                "sender_moniker": "bob",
                "content": "hello",
                "status": "pending",
                "datestamp": datetime(
                    2026, 12, 9, 9, 33, 23,
                    tzinfo=ZoneInfo("America/New_York"),
                ),
            }
        ],
    )
    monkeypatch.setattr(inbox.io, "echo", lambda value, *a, **k: output.append(str(value)))

    inbox._display(workspace)

    assert any("09:33am EST" in line for line in output)
    assert not any("-05:00" in line for line in output)


@pytest.mark.unit
def test_display_uses_numeric_offset_when_datetime_has_no_zone_name(monkeypatch):
    class UnnamedOffset(tzinfo):
        def utcoffset(self, _dt):
            return timedelta(hours=-5)

        def dst(self, _dt):
            return timedelta(0)

        def tzname(self, _dt):
            return None

    output = []
    workspace = InboxWorkspace(
        "alice",
        messages=[
            {
                "id": 8,
                "sender_moniker": "carol",
                "content": "hello",
                "datestamp": datetime(2026, 12, 9, 9, 33, 23, tzinfo=UnnamedOffset()),
            }
        ],
    )
    monkeypatch.setattr(inbox.io, "echo", lambda value, *a, **k: output.append(str(value)))

    inbox._display(workspace)

    assert any("09:33am -05:00" in line for line in output)
