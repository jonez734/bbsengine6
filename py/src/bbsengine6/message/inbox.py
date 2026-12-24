"""Shared, staged message inbox used by Bed and Lettered Olive.

The inbox owns presentation and the local working copy. It never writes to the
database while the user is browsing or editing. The injected ``message_client``
provides ``list_pending(moniker)`` and ``commit(batch_id, operations)``; the
server owns authentication, authorization, idempotency, and atomic persistence.
The inbox client returns aware ``datetime`` objects for message timestamps,
localized to the process timezone for display.
"""

import argparse
import copy
import json
import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from locale import LC_ALL, setlocale
from time import tzset
from typing import Any, Dict, Iterable, List, Optional

from bbsengine6 import bottombar, io
from bbsengine6.menu_next import MenuOption, read_menu
from bbsengine6.util import datestamp

_INBOX_DATETIME_FORMAT = "%Y-%m-%d %I:%M%P %Z (%a)"
_INBOX_OFFSET_FORMAT = "%Y-%m-%d %I:%M%P %:z (%a)"


_ALLOWED_MUTATIONS = {
    "mark_read",
    "mark_delivered",
    "send",
    "reply",
    "expunge",
    "register_type",
}


class _Passthrough:
    """Keep the typed words intact for the inbox's existing command handlers."""

    def parse_args(self, words: List[str]) -> argparse.Namespace:
        return argparse.Namespace(words=list(words))


_PASSTHROUGH = _Passthrough()


def _menu_options() -> tuple[MenuOption, ...]:
    """Full string commands, following Lettered Olive's menu_next line mode."""
    return (
        MenuOption("read", "read a message", aliases=("r",), parser=_PASSTHROUGH),
        MenuOption("reply", "reply to a message", aliases=("re",), parser=_PASSTHROUGH),
        MenuOption("send", "send a message", parser=_PASSTHROUGH),
        MenuOption(
            "send-as", "send as another member", parser=_PASSTHROUGH, sysop_only=True
        ),
        MenuOption(
            "delivered", "mark a message delivered", aliases=("d",), parser=_PASSTHROUGH
        ),
        MenuOption("expunge", "expunge a message", parser=_PASSTHROUGH, sysop_only=True),
        MenuOption(
            "type",
            "register a message type",
            aliases=("register-type",),
            parser=_PASSTHROUGH,
            sysop_only=True,
        ),
        MenuOption("unstage", "remove a staged change", parser=_PASSTHROUGH),
        MenuOption("refresh", "reload pending messages", aliases=("list",)),
        MenuOption("save", "save staged changes"),
        MenuOption("discard", "discard staged changes", aliases=("x",)),
        MenuOption("quit", "leave the inbox", aliases=("q", "exit")),
        # KEY_HELP is an event name, not normally returned as typed input. Keeping
        # it as an alias also handles hosts/readers that pass the symbolic name;
        # the actual F1 path uses read_menu(help=...) synchronously.
        MenuOption("help", "show inbox commands", aliases=("?", "KEY_HELP", "KEY_F1")),
    )


def _help_text(is_sysop: bool) -> str:
    lines = [
        "Inbox commands:",
        "read ID [MONIKER] — show a message and stage it as read.",
        "reply ID TEXT — stage a reply and mark the message read.",
        "send RECIPIENT[,RECIPIENT] TEXT — stage a direct message.",
        "delivered ID [MONIKER] — stage a delivered status.",
        "refresh (or list) — reload pending messages.",
        "save — commit all staged changes atomically.",
        "discard (or x) — discard staged changes.",
        "unstage N — remove one staged change.",
        "help (or ?) — show these commands; F1 also shows this help.",
        "quit (or q) — leave the inbox.",
    ]
    if is_sysop:
        lines.extend(
            [
                "send-as SENDER RECIPIENT[,RECIPIENT] TEXT — stage a sysop send.",
                "read/delivered ID MONIKER — act for another member.",
                "expunge ID — stage a sysop expunge.",
                "type NAME LIMIT DESCRIPTION — register a message type.",
            ]
        )
    return "\n".join(lines)


def _read_inbox_line(prompt: str, **kwargs: Any) -> str:
    """Use the shared inputstring editor and preserve its cancellation result."""
    # 240 is a command-buffer limit, not a display width. Leave max_width unset
    # so inputstring sizes its redraw to the actual terminal columns.
    value = io.inputstring(prompt, max_len=240, **kwargs)
    if value is None:
        raise _InboxInputCancelled
    return value


class _InboxInputCancelled(Exception):
    """The line reader was cancelled without raising EOFError."""


def _choice_words(choice: Any) -> List[str]:
    """Return the canonical command string and its parsed passthrough arguments."""
    key = getattr(choice, "key", None)
    if not isinstance(key, str) or not key:
        raise ValueError("menu_next returned an invalid inbox command")
    args = getattr(choice, "args", None)
    words = getattr(args, "words", []) if args is not None else []
    if not isinstance(words, list) or not all(isinstance(word, str) for word in words):
        raise ValueError("menu_next returned invalid inbox command arguments")
    return [key, *words]


def _validate_json_value(value: Any, path: str = "operation") -> None:
    """Reject Python values that JSON encoding would silently coerce."""
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} contains a non-finite number")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_value(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{path} contains a non-string object key")
            _validate_json_value(item, f"{path}.{key}")
        return
    raise ValueError(f"{path} contains non-JSON value {type(value).__name__}")

# Only ambiguous Save outcomes survive an interrupted inbox invocation. Normal
# unsaved changes remain scoped to the current in-memory workspace and are
# discarded on abnormal exit.
_UNCERTAIN_WORKSPACES: Dict[str, "InboxWorkspace"] = {}


def _workspace_key(moniker: str) -> str:
    return (moniker or "").strip().casefold()


def _remember_uncertain(workspace: "InboxWorkspace") -> None:
    if workspace.commit_uncertain:
        _UNCERTAIN_WORKSPACES[_workspace_key(workspace.moniker)] = workspace


class InboxError(RuntimeError):
    """A client or inbox operation failed without committing staged work."""


@dataclass
class InboxWorkspace:
    """An in-memory inbox snapshot and an atomic set of pending mutations."""

    moniker: str
    messages: List[Dict[str, Any]] = field(default_factory=list)
    operations: List[Dict[str, Any]] = field(default_factory=list)
    batch_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    commit_uncertain: bool = False
    _uncertain_payload: Optional[str] = None

    @property
    def dirty(self) -> bool:
        return bool(self.operations)

    def replace_messages(self, messages: Iterable[Dict[str, Any]]) -> None:
        self.messages = [copy.deepcopy(dict(message)) for message in messages]

    def clear_uncertain_cache(self) -> None:
        key = _workspace_key(self.moniker)
        if _UNCERTAIN_WORKSPACES.get(key) is self:
            _UNCERTAIN_WORKSPACES.pop(key, None)

    def stage(self, operation: Dict[str, Any]) -> None:
        """Append one validated JSON-compatible mutation to the working set."""
        if self.commit_uncertain:
            raise RuntimeError("Save outcome is unknown; retry the identical batch before editing")
        if not isinstance(operation, dict):
            raise TypeError("an inbox mutation must be a mapping")
        op = operation.get("op")
        if op not in _ALLOWED_MUTATIONS:
            raise ValueError(f"unsupported inbox mutation {op!r}")
        # Deep copy now: caller-owned lists/dicts must not be able to mutate a
        # pending operation after it has received its batch/idempotency id.
        staged = copy.deepcopy(operation)
        staged["op"] = op
        try:
            _validate_json_value(staged)
            json.dumps(staged, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("an inbox mutation must contain only JSON values") from exc
        self.operations.append(staged)

    def message(self, message_id: int) -> Optional[Dict[str, Any]]:
        for item in self.messages:
            try:
                if int(item.get("id")) == int(message_id):
                    return item
            except (TypeError, ValueError):
                continue
        return None

    def staged_status(self, message_id: int) -> Optional[str]:
        """Return the latest local status for a message, if one is staged."""
        status = None
        for op in self.operations:
            if op.get("op") in {"mark_read", "mark_delivered"}:
                try:
                    same_id = int(op.get("message_id")) == int(message_id)
                except (TypeError, ValueError):
                    same_id = False
                if same_id:
                    status = "read" if op["op"] == "mark_read" else "delivered"
        return status

    def discard(self) -> None:
        if self.commit_uncertain:
            raise RuntimeError("Save outcome is unknown; retry the identical batch before discarding")
        self.operations.clear()
        self.batch_id = uuid.uuid4().hex

    def unstage(self, index: int) -> Dict[str, Any]:
        """Remove a one-based staged operation after a definitive Save failure."""
        if self.commit_uncertain:
            raise RuntimeError("Save outcome is unknown; retry the identical batch before editing")
        if index < 1 or index > len(self.operations):
            raise IndexError("staged operation index is out of range")
        return self.operations.pop(index - 1)

    def commit(self, client: Any) -> Dict[str, Any]:
        """Commit the whole working set; retain it unchanged on any failure.

        A failed/uncertain request keeps the same id and bytes so retrying is
        safe. The Bed server deduplicates successful retries using ``batch_id``.
        """
        if not self.operations:
            return {"ok": True, "empty": True, "batch_id": self.batch_id}
        try:
            _validate_json_value(self.operations)
            payload = json.dumps(
                self.operations, sort_keys=True, separators=(",", ":"), allow_nan=False
            )
        except (TypeError, ValueError) as exc:
            return {
                "ok": False,
                "code": "invalid_operation_payload",
                "message": str(exc),
                "uncertain": False,
            }
        if self.commit_uncertain and payload != self._uncertain_payload:
            return {
                "ok": False,
                "code": "batch_changed_after_uncertain_save",
                "message": "retry or discard the exact batch whose Save outcome is unknown",
                "uncertain": True,
            }
        try:
            result = client.commit(
                batch_id=self.batch_id,
                operations=copy.deepcopy(self.operations),
                moniker=self.moniker,
            )
        except KeyboardInterrupt:
            self.commit_uncertain = True
            self._uncertain_payload = payload
            raise
        except Exception:
            self.commit_uncertain = True
            self._uncertain_payload = payload
            raise
        if not isinstance(result, dict) or result.get("ok") is not True:
            if isinstance(result, dict):
                if result.get("code") in {
                    "bed_unavailable",
                    "invalid_response",
                    "invalid_commit_response",
                    "invalid_commit_result",
                    "database_error",
                    "unknown",
                }:
                    self.commit_uncertain = True
                    self._uncertain_payload = payload
                    result["uncertain"] = True
                else:
                    self.commit_uncertain = False
                    self._uncertain_payload = None
                return result
            self.commit_uncertain = True
            self._uncertain_payload = payload
            return {
                "ok": False,
                "code": "invalid_commit_response",
                "message": "Bed returned an invalid message commit response",
                "uncertain": True,
            }
        self.operations.clear()
        self.batch_id = uuid.uuid4().hex
        self.commit_uncertain = False
        self._uncertain_payload = None
        return result


def _client_result_messages(result: Any) -> List[Dict[str, Any]]:
    if not isinstance(result, dict):
        raise InboxError("message client returned an invalid inbox response")
    if result.get("ok") is not True:
        code = result.get("code") or "message_list_failed"
        detail = result.get("message") or "could not load inbox"
        raise InboxError(f"{code}: {detail}")
    messages = result.get("messages", [])
    if not isinstance(messages, list):
        raise InboxError("message client returned an invalid messages list")
    return [dict(message) for message in messages if isinstance(message, dict)]


def _load_messages(client: Any, moniker: str) -> List[Dict[str, Any]]:
    return _client_result_messages(client.list_pending(moniker))


def _display(workspace: InboxWorkspace) -> None:
    io.echo("{bold}Message inbox{/all} — %s" % workspace.moniker)
    if not workspace.messages:
        io.echo("No pending messages.")
    for item in workspace.messages:
        message_id = item.get("id", "?")
        sender = item.get("sender_moniker") or "<system>"
        urgency = item.get("urgency") or "ROUTINE"
        status = workspace.staged_status(message_id) or item.get("status") or "pending"
        stamp = _format_message_datestamp(item.get("datestamp"))
        io.echo(
            f"{{labelcolor}}#{{valuecolor}}{message_id} [{urgency}] {status} "
            f"{{labelcolor}}from {{valuecolor}}{sender} {stamp}".rstrip()
        )
        content = str(item.get("content") or "").replace("\r", " ").replace("\n", " ")
        io.echo("  " + content)
    if workspace.dirty:
        io.echo(f"{len(workspace.operations)} staged change(s); nothing is saved yet.")
        if workspace.commit_uncertain:
            io.echo("Save outcome is unknown; retry the same batch before editing or discarding.", level="warn")
        for index, operation in enumerate(workspace.operations, start=1):
            kind = operation.get("op")
            if kind == "send":
                detail = "to %s: %s" % (
                    ",".join(operation.get("recipients", [])),
                    operation.get("content", ""),
                )
            elif kind == "reply":
                detail = "to message #%s: %s" % (
                    operation.get("message_id"), operation.get("text", "")
                )
            elif kind == "register_type":
                detail = str(operation.get("type_name", ""))
            else:
                detail = "message #%s" % operation.get("message_id", "")
            io.echo(f"  [{index}] {kind}: {detail}")
    io.echo("Type a command string; enter help or ? for commands, or press F1 for help.")


def _format_message_datestamp(stamp: Any) -> str:
    """Use a timezone abbreviation when available, otherwise its numeric offset."""
    if stamp is None:
        return ""
    if not isinstance(stamp, datetime):
        raise TypeError("inbox message datestamp must be a datetime")
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("inbox message datestamp must include a timezone")
    format_string = (
        _INBOX_DATETIME_FORMAT if stamp.strftime("%Z") else _INBOX_OFFSET_FORMAT
    )
    return datestamp(stamp, format_string)


def _parse_id(value: str) -> Optional[int]:
    try:
        result = int(value)
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


def _stage_command(workspace: InboxWorkspace, words: List[str], is_sysop: bool) -> str:
    if not words:
        return ""
    command = words[0].lower()
    if command in {"help", "?", "key_help", "key_f1"}:
        for line in _help_text(is_sysop).splitlines():
            io.echo(line)
        return "continue"
    if command in {"read", "r"} and len(words) in (2, 3):
        message_id = _parse_id(words[1])
        target = words[2].strip() if len(words) == 3 else workspace.moniker
        if target.lower() != workspace.moniker.lower() and not is_sysop:
            io.echo("reading another member's message is sysop-only.", level="error")
            return "continue"
        message = workspace.message(message_id) if message_id and target.lower() == workspace.moniker.lower() else None
        if not message_id or (target.lower() == workspace.moniker.lower() and message is None):
            io.echo("No such message in this inbox.", level="warn")
            return "continue"
        if message is not None:
            io.echo("From: %s" % (message.get("sender_moniker") or "<system>"))
            io.echo(str(message.get("content") or ""))
            if message.get("reply_required"):
                options = message.get("reply_options") or []
                if options:
                    io.echo("Reply options:")
                    for option in options:
                        if isinstance(option, dict):
                            key = option.get("key", "")
                            label = option.get("label", "")
                            aliases = option.get("aliases") or []
                            suffix = " (" + ", ".join(str(alias) for alias in aliases) + ")" if aliases else ""
                            io.echo(f"  {key}: {label}{suffix}")
            workspace.stage({"op": "mark_read", "message_id": message_id, "moniker": target})
        return "continue"
    if command in {"reply", "re"} and len(words) >= 3:
        message_id = _parse_id(words[1])
        message = workspace.message(message_id) if message_id else None
        if message is None:
            io.echo("No such message in this inbox.", level="warn")
            return "continue"
        if not message.get("reply_required"):
            io.echo("This message does not request a reply.", level="warn")
            return "continue"
        workspace.stage({"op": "reply", "message_id": message_id, "text": " ".join(words[2:])})
        workspace.stage({"op": "mark_read", "message_id": message_id})
        return "continue"
    if command in {"send", "send-as"} and len(words) >= (4 if command == "send-as" else 3):
        if command == "send-as" and not is_sysop:
            io.echo("send-as is sysop-only.", level="error")
            return "continue"
        sender = words[1] if command == "send-as" else None
        recipient_word = words[2] if sender else words[1]
        content_words = words[3:] if sender else words[2:]
        recipients = [part.strip() for part in recipient_word.split(",") if part.strip()]
        if not recipients:
            io.echo("send needs at least one recipient.", level="error")
            return "continue"
        if not is_sysop and any(recipient.lower() == "@everyone" for recipient in recipients):
            io.echo("@everyone requires a sysop session.", level="error")
            return "continue"
        operation = {
            "op": "send",
            "recipients": recipients,
            "content": " ".join(content_words),
            "channel": "member:direct",
            "urgency": "ROUTINE",
        }
        if sender:
            operation["sender"] = sender
        workspace.stage(operation)
        return "continue"
    if command in {"delivered", "d"} and len(words) in (2, 3):
        message_id = _parse_id(words[1])
        target = words[2].strip() if len(words) == 3 else workspace.moniker
        if target.lower() != workspace.moniker.lower() and not is_sysop:
            io.echo("mark-delivered for another member is sysop-only.", level="error")
        elif not message_id or (target.lower() == workspace.moniker.lower() and workspace.message(message_id) is None):
            io.echo("No such message in this inbox.", level="warn")
        else:
            workspace.stage({"op": "mark_delivered", "message_id": message_id, "moniker": target})
        return "continue"
    if command == "expunge" and len(words) == 2:
        message_id = _parse_id(words[1])
        if not is_sysop:
            io.echo("expunge is sysop-only.", level="error")
        elif not message_id:
            io.echo("expunge needs a positive message ID.", level="error")
        else:
            workspace.stage({"op": "expunge", "message_id": message_id})
        return "continue"
    if command in {"type", "register-type"} and len(words) >= 4:
        if not is_sysop:
            io.echo("register-type is sysop-only.", level="error")
            return "continue"
        try:
            rate_limit = int(words[2])
        except ValueError:
            io.echo("type rate limit must be an integer.", level="error")
            return "continue"
        if rate_limit < 0:
            io.echo("type rate limit cannot be negative.", level="error")
            return "continue"
        workspace.stage(
            {
                "op": "register_type",
                "type_name": words[1],
                "rate_limit_per_hour": rate_limit,
                "description": " ".join(words[3:]),
                "requires_approval": False,
            }
        )
        return "continue"
    if command in {"refresh", "list"} and len(words) == 1:
        return "refresh"
    if command in {"quit", "q", "exit"} and len(words) == 1:
        return "quit"
    if command in {"discard", "x"} and len(words) == 1:
        return "discard"
    if command == "save" and len(words) == 1:
        return "save"
    if command == "unstage" and len(words) == 2:
        try:
            workspace.unstage(int(words[1]))
        except (ValueError, IndexError) as exc:
            io.echo_traceback(f"unstage: {exc}", level="error")
        return "continue"
    io.echo("Unknown command or invalid arguments; type help.", level="warn")
    return "continue"


def _save_prompt(*, uncertain: bool = False) -> str:
    if uncertain:
        choice = io.inputchoice(
            f"{{promptcolor}}Save outcome is unknown. {{optioncolor}}[R]{{promptcolor}}etry the same batch or {{optioncolor}}[C]{{promptcolor}}ancel:{{inputcolor}} ",
            "RC",
            default="C",
        )
        return (choice or "C").upper()
    choice = io.inputchoice(
        f"{{promptcolor}}Save staged message changes? {{optioncolor}}[S]{{promptcolor}}ave, {{optioncolor}}[D]{{promptcolor}}iscard, {{optioncolor}}[C]{{promptcolor}}ancel:{{inputcolor}} ",
        "SDC",
        default="C",
    )
    return (choice or "C").upper()


def _run_inbox_loop(
    client: Any,
    moniker: str,
    *,
    is_sysop: bool = False,
    workspace: Optional[InboxWorkspace] = None,
) -> bool:
    """Run the shared interactive inbox against a synchronous message client."""
    moniker = (moniker or "").strip()
    if not moniker:
        io.echo("inbox: no authenticated member is available", level="error")
        return False
    cached = _UNCERTAIN_WORKSPACES.get(_workspace_key(moniker))
    if cached is not None:
        if workspace is not None and workspace is not cached and workspace.dirty:
            io.echo(
                "A previous Save is unresolved; retry or resolve it before staging another command.",
                level="error",
            )
            return False
        workspace = cached
    else:
        workspace = workspace or InboxWorkspace(moniker=moniker)
    if not workspace.messages:
        try:
            workspace.replace_messages(_load_messages(client, moniker))
        except Exception as exc:
            io.echo_traceback(f"inbox: could not load inbox: {exc}", level="error")
            return False

    while True:
        _display(workspace)
        try:
            choice = read_menu(
                f"{{promptcolor}}inbox> {{inputcolor}}",
                _menu_options(),
                mode="line",
                state=argparse.Namespace(is_sysop=is_sysop),
                help=lambda: _help_text(is_sysop),
                reader=_read_inbox_line,
            )
            words = _choice_words(choice)
        except KeyboardInterrupt:
            if workspace.commit_uncertain:
                _remember_uncertain(workspace)
                io.echo(
                    "Save outcome is unknown; the staged batch is retained. "
                    "Use save or quit to retry it.",
                    level="warn",
                )
                continue
            if workspace.dirty:
                io.echo("Unsaved message changes discarded.", level="warn")
            return False
        except _InboxInputCancelled:
            if workspace.dirty:
                _remember_uncertain(workspace)
                notice = (
                    "Save outcome is unknown; check the inbox after reconnecting."
                    if workspace.commit_uncertain
                    else "Unsaved message changes discarded."
                )
                io.echo(notice, level="warn")
            return False
        except EOFError:
            if workspace.dirty:
                _remember_uncertain(workspace)
                notice = (
                    "Save outcome is unknown; retry this batch in the same process if possible."
                    if workspace.commit_uncertain
                    else "Unsaved message changes discarded."
                )
                io.echo(notice, level="warn")
            return False
        except ValueError as exc:
            io.echo_traceback(f"invalid command: {exc}", level="error")
            continue
        try:
            action = _stage_command(workspace, words, is_sysop)
        except (RuntimeError, TypeError, ValueError) as exc:
            io.echo_traceback(str(exc), level="warn")
            continue
        if action == "continue":
            continue
        if action == "refresh":
            try:
                workspace.replace_messages(_load_messages(client, moniker))
            except Exception as exc:
                io.echo_traceback(f"inbox: could not refresh inbox: {exc}", level="error")
            continue
        if action == "discard":
            try:
                workspace.discard()
            except RuntimeError as exc:
                io.echo_traceback(f"inbox: runtime error {exc}")
                continue
            workspace.clear_uncertain_cache()
            return True
        if action == "save":
            if not workspace.dirty:
                io.echo("No staged changes.")
                continue
            decision = "S"
        elif action == "quit":
            if not workspace.dirty:
                return True
            decision = _save_prompt(uncertain=workspace.commit_uncertain)
        else:
            continue

        if decision == "C":
            continue
        if decision == "D":
            try:
                workspace.discard()
            except RuntimeError as exc:
                io.echo(str(exc), level="warn")
                continue
            workspace.clear_uncertain_cache()
            return True
        if decision not in ("S", "R"):
            continue
        try:
            result = workspace.commit(client)
        except KeyboardInterrupt:
            workspace.commit_uncertain = True
            workspace._uncertain_payload = json.dumps(
                workspace.operations,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            _remember_uncertain(workspace)
            io.echo(
                "Save outcome is unknown; the staged batch is retained. "
                "Retry it before exiting.",
                level="warn",
            )
            continue
        except Exception as exc:
            workspace.commit_uncertain = True
            workspace._uncertain_payload = json.dumps(
                workspace.operations, sort_keys=True, separators=(",", ":")
            )
            _remember_uncertain(workspace)
            io.echo_traceback(f"inbox: Save outcome is unknown; retry the same batch: {exc}", level="error")
            continue
        if result.get("ok") is not True:
            if workspace.commit_uncertain:
                _remember_uncertain(workspace)
            else:
                workspace.clear_uncertain_cache()
            qualifier = (
                "Save outcome is unknown; retry the same batch"
                if result.get("uncertain")
                else "staged changes retained"
            )
            io.echo(
                "inbox: save failed; " + qualifier + ": "
                + str(result.get("message") or result.get("code") or "unknown error"),
                level="error",
            )
            continue
        for error in result.get("handler_errors", []):
            io.echo(
                "Saved message data, but a reply handler is still pending: "
                + str(error.get("message") or error.get("code") or "unknown error"),
                level="warn",
            )
        io.echo("Message changes saved.", level="ok")
        workspace.clear_uncertain_cache()
        return True


def run_inbox(
    client: Any,
    moniker: str,
    *,
    is_sysop: bool = False,
    workspace: Optional[InboxWorkspace] = None,
) -> bool:
    """Run the inbox, initializing the terminal bar only when no host owns it."""
    owns_bottombar = not bottombar.is_initialized()
    if owns_bottombar:
        bottombar.init()
    try:
        return _run_inbox_loop(
            client,
            moniker,
            is_sysop=is_sysop,
            workspace=workspace,
        )
    finally:
        if owns_bottombar:
            bottombar.shutdown()


def init(args: argparse.Namespace, **kwargs: dict) -> Optional[bool]:
    return True


def access(args: argparse.Namespace, op: str, **kwargs: dict) -> Optional[bool]:
    # The Bed batch endpoint is the authorization boundary. This loader check
    # permits module resolution only; it does not grant message privileges.
    return op == "run"


def buildargs(args: argparse.Namespace, **kwargs: dict) -> Optional[argparse.ArgumentParser]:
    return None


def main(args: argparse.Namespace, **kwargs: dict) -> Optional[bool]:
    setlocale(LC_ALL, "")
    tzset()

    client = kwargs.get("message_client")
    if client is None:
        from .transport import make_sync_client

        client = make_sync_client(args, kwargs.get("bedsession"))
    moniker = kwargs.get("moniker")
    if not moniker:
        bedsession = kwargs.get("bedsession")
        moniker = getattr(bedsession, "identity", None)
    if not moniker:
        from bbsengine6.member import getcurrentmoniker

        moniker = getcurrentmoniker()


    is_sysop = bool(kwargs.get("is_sysop", False))
    if not is_sysop:
        bedsession = kwargs.get("bedsession")
        is_sysop = bool(getattr(bedsession, "is_sysop", False))
    from bbsengine6.io.getch import suspend_message_key_handler

    with suspend_message_key_handler():
        return run_inbox(
            client,
            str(moniker or ""),
            is_sysop=is_sysop,
            workspace=kwargs.get("workspace"),
        )


__all__ = ["InboxError", "InboxWorkspace", "access", "buildargs", "init", "main", "run_inbox"]
