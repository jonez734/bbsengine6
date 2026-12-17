# Channel — remaining operational checks

Canonical implementation and API contract: [`../specs/channel.md`](../specs/channel.md). The channel service, subscription
state, announce-only/restricted access, mute handling, auto-seed, CLI, and WebSocket paths are implemented and covered by the
tests listed in that spec.

## Operator follow-up

These are manual operator checks against the target database; they are not automated in the unit suite. The current smoke-test
database is `zoid6test`.

- [ ] On a fresh database, smoke-test the BBS Engine installation as a database superuser:
      `bbsengine6 --install --databasename=zoid6test --databaseuser=<superuser>`
- [x] Smoke-test the service-side startup check as the ordinary service role (no superuser required):
      `bbsengine6 --startup --databasename zoid6test --databaseuser "$USER"`
      Returned 0 and reported `installed (67/67)` as the non-superuser `opencode` role. This is a read-only manifest
      check. The installed executable is generated from `pyproject.toml`; `python -m bbsengine6.startup` instead runs
      the privileged bootstrap path (`stage_zero`) and is not a substitute for this check.
- [x] Read-only channel CLI on `zoid6test`:
      `console --databasename zoid6test --databaseuser "$USER" channel --moniker alice list`
      Returned `success: true` and the channel list. In this non-member sandbox shell, the console bottom bar also emitted
      no-member/`NEEDINFO` connection warnings; that did not prevent the channel query from succeeding. Recheck from a
      mapped operator login for a clean production-style transcript.

`bbsengine6` and `console` are installed BBS Engine scripts. Global database options must precede the `console` subcommand;
channel verbs are nested under `channel` (for example, `channel list`), not named `channel-list`.

## Connection ownership

Channel service operations use scoped `database.connect(..., set_role=False)` contexts and do not retain or close a shared
pool. Cross-project pool-lifetime rules are tracked in [`../../../specs/CONN_POOL_PATTERN.md`](../../../specs/CONN_POOL_PATTERN.md),
not in this channel todo.

## Resolved test failures

- [x] `tests/test_console_member_add_edit.py::TestConfigureRoleSuperuserGuard::test_skips_privs_when_role_is_superuser`
- [x] `tests/test_console_member_add_edit.py::TestConfigureRoleSuperuserGuard::test_runs_privs_when_role_is_not_superuser`

Both tests pass on the current checkout.

## Related

- [`../specs/channel.md`](../specs/channel.md) — full channel behavior and test coverage.
- [`menu_next.md`](menu_next.md) — menu/announcement integration.
