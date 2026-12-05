# Message replies (threaded, flagged, handler-routed)

Status: planned. Not built. Depends on nothing else here; the command-class filter (`command-classes.md`) is built and
is used for plain-text fallbacks.

## Next steps

1. `sql/migrate_message_reply.sql` and the fresh-install columns in `sql/message.sql`.
2. `message/reply.py`: registry, `Reply`, `send` extension, `reply_to`, `thread`.
3. `message.show(message)` for terminal games (sets prefixed variables, echoes the template, clears them).
4. Tests as listed below. Build order follows the steps at the end of this file.


## Goal

A message can ask its recipient for a reply. The reply is threaded under the message it answers, the sender chooses
from caller-defined options (for example `yes` or `no`), and a handler registered by the owning game acts on the
answer. The feature is generic: bbsengine6 owns the schema and API, and bed and each game only supply options and
handlers. bbsengine6 has no default option set.

## Decisions (settled)

- Replies are rows in `engine.__message`, not a new table. A reply points at its parent with `parentmessageid`.
- A reply-required flag lives on the message: `reply_required`.
- One reply per recipient is a flag on the parent: `reply_once`. A partial unique index enforces it.
- Handlers are a **registry**: the owning game registers `name -> function` at startup. A message stores only the
  name, never a module path, so a message cannot make the server import arbitrary code.
- Option sets are defined by the caller. Each option is `(key, label, aliases)`. A reply matches the trimmed,
  case-insensitive key first, then the aliases; a match sets `choice` to the key. So `Yes`, ` y ` and `yes` all give
  `choice="yes"` when `yes` has alias `y`.
- **Free text:** a reply that matches no option is stored as free text (`choice` is `None`), so the handler can act on
  the body. Free text is allowed whenever the message has options (`reply_free_text`, default true).
- **Length cap:** replies longer than `message.reply_max_length` (default 1024 characters, config key in bbsengine6's
  config) are refused with a code and nothing is stored. Replies are never truncated.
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
| reply_free_text | boolean | not null, default true; a reply that matches no option is stored as free text |

One reply per sender per parent is enforced by a `reply_once_key` column, not by reading the parent's flag inside an
index (a partial index cannot see another row). When a reply is stored and its parent has `reply_once`, the reply's
`reply_once_key` is set to `<parentmessageid>:<sender_moniker>`. A unique index on `reply_once_key` (partial, where the
key is not null) refuses a second reply from the same sender. Replies to parents without `reply_once` leave the key
null, so they are not constrained.

Note: `reply_once` means one reply per sender. A battle that allows several invalid tries relies on free-text replies,
which are also one per sender under `reply_once`. So a battle notice that wants retries must leave `reply_once` off and
count its own invalid replies in the thread (see empyre's wiring todo).

Existing databases: a migration script `sql/migrate_message_reply.sql` adds the columns, the self-FK, and the index. It
is idempotent (`add column if not exists`, drop and re-add the constraint). Fresh installs get the same shape from
`sql/message.sql`.

## Python API (`bbsengine6/message/reply.py`, new)

- `register_reply_handler(name, fn)`: fn is called as `fn(args, message, recipient, choice, body)`. `choice` is the matched
  option key, or `None` for free text; `body` is always the full trimmed reply, so a handler can read values such as
  "reschedule, call 555-0100". The handler may return a follow-up
  message spec, which is sent the same way. Re-registering a name replaces it; an unknown name at reply time is logged
  and the reply is kept.
- `Reply(expect=True, options=[(key, label, aliases), ...], handler=name, to_one=False, free_text=True,
  wait_seconds=None, expires=None)`. `options` is caller-defined; `aliases` may be empty.
- `send(channel, recipients, template, reply=Reply(...))`: stores the flags on the parent. Raises `ValueError` when
  `to_one` is set and `len(recipients) != 1`.
- `reply_to(message_id, moniker, text)`: validates the message exists and expects a reply, that `moniker` is a
  recipient, that the parent is not expired, that the text is within the length cap, and that no reply exists for this
  sender under `reply_once`. Matches the text to an option (key, then aliases); with no match, stores it as free text
  when `reply_free_text` allows. Stores the reply as a child message and calls the handler. Returns a result dict with
  `ok` and a code.
- `thread(parent_id)`: the parent and its replies, oldest first.
- `get_pending` and friends skip rows where `parentmessageid is not null`.

## Steps

1. Tests first: `tests/test_message_reply.py` covering the to-one guard, registry register and lookup, an unknown
   handler, duplicate replies refused under `reply_once`, an option matched by key and by alias, case and whitespace,
   free text stored when allowed and refused when `reply_free_text` is off, a reply over the length cap refused,
   a reply from a non-recipient refused, an expired reply refused, `thread` order, pending lists excluding replies,
   and `set null` on expunge.
2. Migration `sql/migrate_message_reply.sql` plus the fresh-install change to `sql/message.sql`.
3. `message/reply.py` implementation to make the tests pass.
4. Run the bbsengine6 suite; no regressions against the baseline.
5. Commit in steps: migration, API, tests.

## Open

- Group waits are decided by the caller (empyre waits for the first reply). The framework only records replies.
- Whether a reply's own handler can send further replies (chaining). Allowed by the design, not tested yet.
- Whether `reply_max_length` should be per message rather than global (a global default is the plan for now).
