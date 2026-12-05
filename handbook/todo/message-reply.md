# Message replies (threaded, flagged, handler-routed)

Status: planned. Nothing here is built yet.

## Goal

A message can ask its recipient for a reply. The reply is threaded under the message it answers, the sender chooses
from fixed options (for example `C` or `R`), and a handler registered by the owning game acts on the answer. The
feature is generic: bbsengine6 owns the schema and API, and bed and each game only supply options and handlers.

## Decisions (settled)

- Replies are rows in `engine.__message`, not a new table. A reply points at its parent with `parentmessageid`.
- A reply-required flag lives on the message: `reply_required`.
- One reply per recipient is a flag on the parent: `reply_once`. A partial unique index enforces it.
- Handlers are a **registry**: the owning game registers `name -> function` at startup. A message stores only the
  name, never a module path, so a message cannot make the server import arbitrary code.
- A reply is the option key typed by itself, trimmed and case-insensitive (`C`, `c`, ` R `).
- Only the recipient may reply. Enforced in `reply_to`, not in the caller.
- Replies are hidden from normal pending lists and shown in the thread (`thread(parent_id)`).
- `parentmessageid` is `on delete set null`: an expunged parent leaves its replies in place.
- A reply's channel is the parent's channel, so a thread groups under one channel.
- `send` takes a list of recipients. `Reply(to_one=True)` is a guard: a group send raises before anything is stored.
- A required reply expires when the sender's wait ends. A later reply is refused.

## Schema

`engine.__message` gains:

| Column | Type | Notes |
|--------|------|-------|
| parentmessageid | bigint | FK to engine.__message(id), on delete set null |
| reply_required | boolean | not null, default false |
| reply_once | boolean | not null, default false (parent flag) |
| reply_options | jsonb | list of {"key", "label"} |
| reply_handler | text | a registered handler name |
| reply_to_one | boolean | refuse group sends when set |
| reply_expires | timestamptz | refuse replies after this |
| reply_once_key | text | null unless the parent has reply_once; unique where not null |

One reply per sender per parent is enforced by a `reply_once_key` column, not by reading the parent's flag inside an
index (a partial index cannot see another row). When a reply is stored and its parent has `reply_once`, the reply's
`reply_once_key` is set to `<parentmessageid>:<sender_moniker>`. A unique index on `reply_once_key` (partial, where the
key is not null) refuses a second reply from the same sender. Replies to parents without `reply_once` leave the key
null, so they are not constrained.

Existing databases: a migration script `sql/migrate_message_reply.sql` adds the columns, the self-FK, and the index. It
is idempotent (`add column if not exists`, drop and re-add the constraint). Fresh installs get the same shape from
`sql/message.sql`.

## Python API (`bbsengine6/message/reply.py`, new)

- `register_reply_handler(name, fn)`: fn is called as `fn(args, message, recipient, choice)` and may return a follow-up
  message spec, which is sent the same way. Re-registering a name replaces it; an unknown name at reply time is logged
  and the reply is kept.
- `Reply(expect=True, options=[(key, label), ...], handler=name, to_one=False, wait_seconds=None, expires=None)`.
- `send(channel, recipients, template, reply=Reply(...))`: stores the flags on the parent. Raises `ValueError` when
  `to_one` is set and `len(recipients) != 1`.
- `reply_to(message_id, moniker, choice)`: validates the message exists and expects a reply, that `moniker` is a
  recipient, that the parent is not expired, that the choice matches an option, and that no reply exists for this
  sender. Stores the reply as a child message and calls the handler. Returns a result dict with `ok` and a code.
- `thread(parent_id)`: the parent and its replies, oldest first.
- `get_pending` and friends skip rows where `parentmessageid is not null`.

## Steps

1. Tests first: `tests/test_message_reply.py` covering the to-one guard, registry register and lookup, an unknown
   handler, duplicate replies refused, invalid keys refused, a reply from a non-recipient refused, an expired reply
   refused, case and whitespace in the key, `thread` order, pending lists excluding replies, and `set null` on expunge.
2. Migration `sql/migrate_message_reply.sql` plus the fresh-install change to `sql/message.sql`.
3. `message/reply.py` implementation to make the tests pass.
4. Run the bbsengine6 suite; no regressions against the baseline.
5. Commit in steps: migration, API, tests.

## Open

- Group waits are decided by the caller (empyre waits for the first reply). The framework only records replies.
- Whether a reply's own handler can send further replies (chaining). Allowed by the design, not tested yet.
