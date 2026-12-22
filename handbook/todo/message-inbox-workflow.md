# Unified `message inbox` workflow

Status: complete

## Goal

Expose the shared staged inbox as `message inbox` in Bed's existing operations
CLI and Lettered Olive's existing `message` command. F2 opens the same inbox.
Do not install or add a new `msg` command: that name is reserved for the existing
locale-message tool. Preserve Bed's one-shot `message` operations and LO's
quick-send behavior.

## Ownership and entry points

- Keep `bbsengine6.message.inbox` as the shared UI/change-set implementation and
  preserve the package-root no-op `main()`.
- Bed's existing `message` CLI gets an `inbox` subcommand that calls the shared
  module; existing `pending`, `send`, `watch`, and other operations remain.
- LO accepts `message inbox` through its existing built-in `message` handler;
  bare `message --to ... --body ...` remains the quick-send composer.
- LO F2 continues to launch the same inbox from modern input APIs. Remove the
  separate LO `msg` menu entry and any `msg` console alias created for this work.
- Prompt for Bed auth on every Bed-backed `message` operation when the token is
  missing or invalid. Explicit `--direct` mode remains local and does not prompt.

## In-memory transaction behavior

- Stage every inbox mutation: status changes, sends, replies, expunges, and
  message-type/admin changes.
- Normal exit from a dirty inbox offers Save / Discard / Cancel; Save sends one
  authenticated atomic batch, Discard performs no write, Cancel resumes.
- A definitive server rejection leaves the batch editable. A network-ambiguous
  Save locks the exact payload/idempotency key for retry in the active process;
  process crash can lose this in-memory retry envelope.
- Bind each idempotency key to its exact operation JSON. Reject a reused key
  with a different payload.
- Validate all operations and sysop permissions before writing. Commit all DB
  effects in one transaction. Run reply handlers post-commit through a
  transaction-held outbox row claim; pass stable operation IDs for idempotent
  retry and clear completed payloads.

## F2 dispatch

- Keep a synchronous foreground F2 handler scoped to the active LO session;
  do not launch the inbox from asynchronous key-event subscribers.
- Cover modern `getch`, `inputstring`, `inputchoice`, and the visual editor;
  leave legacy `io.input` unchanged.
- Forward args, pool, Bed session, moniker, and sysop status. Suspend F2 inside
  the inbox so it cannot recursively launch itself.

## Work items

- [x] Remove the Bed `msg` alias and LO `msg` menu entry; remove the generated
      `/home/opencode/.venv/bin/msg` wrapper without touching the locale tool.
- [x] Add Bed `message inbox` dispatch to the shared inbox, preserving existing
      Bed one-shot subcommands.
- [x] Add LO `message inbox` dispatch while preserving bare `message` send;
      remove `msg`-specific shell launch plumbing and retain global F2.
- [x] Prompt for Bed auth on all Bed-backed `message` operations when no valid
      token is present; preserve direct mode.
- [x] Keep Bed atomic batch SQL/client, role grants, pending reply metadata,
      strict staged JSON, exact-payload idempotency, and outbox claims.
- [x] Update Bed/LO/bbsengine docs and tests to cover the unified command surface
      and locale-`msg` non-interference.
- [x] Run focused and broad tests; verify `message inbox`, F2 flow, auth prompt,
      atomic rollback, and SQL install order.

## Environment note

The Bed package installs `message`; this feature no longer installs `msg`. The
shared venv's Bed package is editable, and `type -a msg` reports no Bed-generated
alias in this sandbox. No locale-message executable was removed or modified.
The shared venv still contains the older bbsengine6 0.5.1 wheel; `message inbox`
requires installing the updated bbsengine6 package. The BBS editable install was
blocked by the existing `py/src/bbsengine6.egg-info` directory owned by `zoid6`
(mode `2755`), which was not modified. Source-level integration tests pass.

## Acceptance criteria

- `message inbox` in Bed CLI and LO opens the same `bbsengine6.message.inbox`.
- Bare LO `message --to ... --body ...` remains the existing quick-send path.
- No locale `msg` executable or command is overwritten by this feature.
- F2 opens the inbox only in an active LO session and never recursively.
- Saves are atomic for DB changes; sysop authorization is server-enforced.
- Missing/expired Bed auth prompts on Bed-backed `message` paths; direct mode is
  unchanged.
