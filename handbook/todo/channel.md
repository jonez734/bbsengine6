# Channel — remaining operational checks

Canonical implementation and API contract: [`../specs/channel.md`](../specs/channel.md). The channel service, subscription
state, announce-only/restricted access, mute handling, auto-seed, CLI, and WebSocket paths are implemented and covered by the
tests listed in that spec.

## Operator follow-up

These are manual production checks and require the target database; they are not automated in the unit suite.

- [ ] Smoke-test production startup/bootstrap:
      `python -m bbsengine6.startup --databasename zoid6dev --databaseuser "$USER"`
- [ ] Smoke-test the read-only channel CLI after bootstrap:
      `console --databasename zoid6dev --databaseuser "$USER" channel --moniker alice list`

`console` is the installed BBS Engine script. Global database options must precede the subcommand; channel verbs are nested
under `channel` (for example, `channel list`), not named `channel-list`.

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
