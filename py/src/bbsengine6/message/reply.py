"""Threaded, flagged message replies (see handbook/todo/message-reply.md).

A message may ask its recipient for a reply. The reply is a child message (``parentmessageid``) whose text is matched
against the parent's options. Handlers that act on a reply are registered by name, so a stored message names a
handler but can never make the server import arbitrary code.

This module holds the pure rules: the handler registry, the option matcher, the length cap and the to-one guard.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

# Default cap on a reply's length in characters. Replies over the cap are refused, never truncated. The live value
# comes from the bbsengine6 config key message.reply_max_length (see reply_max_length()).
DEFAULT_REPLY_MAX_LENGTH: int = 1024

_handlers: Dict[str, Callable[..., Any]] = {}

DEFAULT_CONFIG_PATH = "bbsengine6.json"


def reply_max_length(path=None) -> int:
    """The reply length cap from the config key ``message.reply_max_length`` (default 1024, floored at 1).

    A missing file, a missing key, or a non-numeric value all give the default.
    """
    from pathlib import Path

    from bbsengine6.config import get_section, load_json_file

    section = get_section(load_json_file(Path(path or DEFAULT_CONFIG_PATH)), "message")
    try:
        value = int(section.get("reply_max_length", DEFAULT_REPLY_MAX_LENGTH))
    except (TypeError, ValueError):
        return DEFAULT_REPLY_MAX_LENGTH
    return max(value, 1)


def register_reply_handler(name: str, fn: Callable[..., Any]) -> None:
    """Register ``fn`` under ``name``. The owning game does this at startup.

    ``fn`` is called as ``fn(args, message, recipient, choice, body)``. Re-registering a name replaces the handler.
    """
    if not name or not isinstance(name, str):
        raise ValueError("a handler needs a name")
    _handlers[name] = fn


def get_reply_handler(name: Optional[str]) -> Optional[Callable[..., Any]]:
    """The handler registered under ``name``, or None when there is none."""
    if not name:
        return None
    return _handlers.get(name)


@dataclass
class Reply:
    """What a sender asks of the recipient: whether a reply is expected, the options, and how the reply is handled.

    ``options`` is caller-defined: each option is ``(key, label, aliases)``. ``key`` is what the handler receives as
    ``choice``; ``aliases`` map to it. ``free_text`` allows a reply that matches no option (stored as free text).
    """

    expect: bool = True
    options: List[Tuple[str, str, List[str]]] = field(default_factory=list)
    handler: Optional[str] = None
    to_one: bool = False
    free_text: bool = True
    wait_seconds: Optional[float] = None
    expires: Any = None


_WORD_RE = None


def _first_word(text: str) -> str:
    """The leading run of letters and digits of the trimmed text. ``Y, start`` gives ``Y``; ``yesterday`` gives itself."""
    import re

    global _WORD_RE
    if _WORD_RE is None:
        _WORD_RE = re.compile(r"[A-Za-z0-9]+")
    m = _WORD_RE.match(text.strip())
    return m.group(0).lower() if m else ""


def match_choice(text: Optional[str], options: Sequence[Tuple[str, str, Sequence[str]]]) -> Tuple[Optional[str], str]:
    """Match the first word of a reply to an option. Returns ``(key, reason)``.

    Rules, applied to the first word only (case-insensitive):
    1. An exact key or alias wins (``c`` is an alias of ``confirm``, so it matches ``confirm`` even though ``cancel``
       starts with ``c``).
    2. Otherwise the word is a prefix of exactly one key or alias: that option wins (``ye`` gives ``yes``).
    3. A word that is a prefix of several options is ``ambiguous``.
    4. Anything else, including a word longer than every key (``yesterday``), is ``no_match``.

    ``reason`` is ``matched``, ``ambiguous`` or ``no_match``. A key later in the text never matches.
    """
    if text is None:
        return None, "no_match"
    word = _first_word(text)
    if not word:
        return None, "no_match"

    candidates = []  # (key, token) for every key and alias
    for key, _label, aliases in options:
        candidates.append((key, str(key).strip().lower()))
        for alias in aliases or ():
            candidates.append((key, str(alias).strip().lower()))

    for key, token in candidates:
        if word == token:
            return key, "matched"

    prefixed = {key for key, token in candidates if token.startswith(word)}
    if len(prefixed) == 1:
        return prefixed.pop(), "matched"
    if len(prefixed) > 1:
        return None, "ambiguous"
    return None, "no_match"


def check_length(text: str, max_length: int = DEFAULT_REPLY_MAX_LENGTH) -> Optional[str]:
    """None when the reply fits the cap, else the refusal code ``reply_too_long``."""
    if len(text) > max_length:
        return "reply_too_long"
    return None


def check_to_one(recipients: Sequence[str], reply: Reply) -> None:
    """Raise ValueError when ``reply.to_one`` is set and there is not exactly one recipient. Runs before anything is
    stored, so a refused send leaves no rows behind."""
    if reply.to_one and len(recipients) != 1:
        raise ValueError(f"reply.to_one needs exactly one recipient, got {len(recipients)}")


def _now_utc():
    import datetime as _dt

    return _dt.datetime.now(_dt.timezone.utc)


def reply_to(conn, message_id: int, moniker: str, text: str, *, args=None, max_length: Optional[int] = None) -> Dict[str, Any]:
    """Store ``moniker``'s reply to message ``message_id``, then call its handler.

    Refusals (nothing is stored) carry a ``code``: ``no_such_message``, ``no_reply_expected``, ``not_recipient``,
    ``expired``, ``reply_too_long``, ``invalid_choice`` (no match and free text is off), ``already_replied`` (under
    reply_once). A stored reply returns ``ok``, ``message_id`` (the reply's id), ``choice`` (the matched key, or None for
    free text) and ``body`` (the trimmed text).
    """
    body = (text or "").strip()
    if max_length is None:
        max_length = reply_max_length()

    parent = conn.execute(
        "select id, channel, reply_required, reply_once, reply_options, reply_handler, reply_free_text, reply_expires "
        "from engine.__message where id = %s",
        (message_id,),
    ).fetchone()
    if parent is None:
        return {"ok": False, "code": "no_such_message"}
    (pid, channel, required, once, options_json, handler_name, free_text, expires) = parent
    if not required:
        return {"ok": False, "code": "no_reply_expected"}

    is_recipient = conn.execute(
        "select 1 from engine.__message_recipient where message_id = %s and recipient_moniker = %s",
        (message_id, moniker),
    ).fetchone()
    if is_recipient is None:
        return {"ok": False, "code": "not_recipient"}

    if expires is not None and _now_utc() > expires:
        return {"ok": False, "code": "expired"}

    too_long = check_length(body, max_length)
    if too_long:
        return {"ok": False, "code": too_long}

    options = [(o["key"], o.get("label", ""), o.get("aliases", [])) for o in (options_json or [])]
    choice, reason = match_choice(body, options)
    if choice is None and not free_text:
        return {"ok": False, "code": "invalid_choice", "reason": reason}

    once_key = f"{message_id}:{moniker}" if once else None
    if once_key is not None:
        dup = conn.execute("select 1 from engine.__message where reply_once_key = %s", (once_key,)).fetchone()
        if dup is not None:
            return {"ok": False, "code": "already_replied"}

    row = conn.execute(
        "insert into engine.__message (channel, sender_moniker, content, source, parentmessageid, data, reply_once_key) "
        "values (%s, %s, %s, 'member', %s, %s::jsonb, %s) returning id",
        (channel, moniker, body, pid, _json({"choice": choice, "reason": reason}), once_key),
    ).fetchone()
    reply_id = row[0]

    handler = get_reply_handler(handler_name)
    if handler is not None:
        handler(args, {"id": message_id}, moniker, choice, body, reason)
    return {"ok": True, "message_id": reply_id, "choice": choice, "reason": reason, "body": body}


def _json(value):
    import json

    return json.dumps(value)


def thread(conn, parent_id: int):
    """The parent message followed by its replies, oldest first. Each row is a dict with ``id``, ``parentmessageid``,
    ``sender_moniker``, ``body`` (the stored content) and ``datestamp``."""
    rows = conn.execute(
        "select id, parentmessageid, sender_moniker, content, datestamp from engine.__message "
        "where id = %s or parentmessageid = %s order by datestamp, id",
        (parent_id, parent_id),
    ).fetchall()
    return [
        {"id": r[0], "parentmessageid": r[1], "sender_moniker": r[2], "body": r[3], "datestamp": r[4]}
        for r in rows
    ]


def pending_for(conn, moniker: str):
    """Pending messages for ``moniker``, with replies left out (they show only in the thread)."""
    rows = conn.execute(
        "select m.id, m.parentmessageid, m.content from engine.__message m "
        "join engine.__message_recipient r on r.message_id = m.id "
        "where r.recipient_moniker = %s and m.parentmessageid is null order by m.id",
        (moniker,),
    ).fetchall()
    return [{"id": r[0], "parentmessageid": r[1], "content": r[2]} for r in rows]


def send_reply_request(conn, channel: str, sender: str, recipients, template: str, reply: Reply,
                       template_vars: Optional[Dict[str, Any]] = None) -> int:
    """Store a message that asks each recipient for a reply, and return its id.

    ``reply.to_one`` is checked first, so a refused send stores nothing. The reply flags live on the parent row.
    ``template`` is stored unrendered (placeholders such as ``{var:empyre.attackermoniker}``), and ``template_vars``
    is stored alongside it, so display can fill the placeholders with io.setvar.
    """
    import json

    check_to_one(recipients, reply)
    options = [[key, label, list(aliases or [])] for key, label, aliases in reply.options]
    options_json = [{"key": k, "label": l, "aliases": a} for k, l, a in options]
    row = conn.execute(
        "insert into engine.__message (channel, sender_moniker, content, source, template, template_vars, "
        "reply_required, reply_once, reply_options, reply_handler, reply_to_one, reply_free_text, reply_expires) "
        "values (%s, %s, %s, 'member', %s, %s::jsonb, %s, %s, %s::jsonb, %s, %s, %s, %s) returning id",
        (
            channel, sender, template, template, json.dumps(template_vars or {}), reply.expect, False,
            json.dumps(options_json), reply.handler, reply.to_one, reply.free_text, reply.expires,
        ),
    ).fetchone()
    pid = row[0]
    for r in recipients:
        conn.execute(
            "insert into engine.__message_recipient (message_id, recipient_moniker) values (%s, %s)",
            (pid, r),
        )
    return pid
