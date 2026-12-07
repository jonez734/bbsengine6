# Legacy SQL drift: blurb, sig, group, fortune objects

Status: deferred. Decision: keep source as-is and record the drift (option 3).

## What differs

The source SQL in `py/src/bbsengine6/sql/` defines objects that are absent from
both `zoid6` and `zoid6test`:

- Tables: `engine.__blurb`, `engine.map_blurb_flag`, `engine.map_blurb_tag`,
  `engine.map_blurb_sig`, `engine.map_member_blurb_read`, `engine.blurb_flag`,
  `engine.__blocklist`, `engine.__group`, `engine.map_group_member`,
  `engine.__mantra`, `engine.__tag`, `engine.shellcommand`,
  `engine.map_sig_moderator`, `engine.map_sigop_sigpath`,
  `engine.subscribe_blurb`, `engine.subscribe_sig`,
  `engine.map_membermoniker_inetaddr`.
- Views: `engine.blurb`, `engine.fortune`, `engine.prg`, `engine.site`,
  `siteauth`, `fails`. `engine.log` exists on the live database only as `casino.log`.
- Functions: `createschema`, `engine.buildsiguri`, `engine.getmemberflags`,
  `engine.getsubblurbs`.
- Indexes on the above tables (13, including `idx_engine_group_member`,
  `idx_map_blurb_flag`, `idx_subscribe_sig`).

## Why it matters

Live Python still reads these objects: `blurb.py` uses `engine.__blurb` and
`engine.map_blurb_flag`, and `database.py` lists `engine.__blurb` in its
table set. Either the removal was unfinished or the deployment never created
them. Do not change the SQL or the Python until one of these is decided:

1. Retire them: delete the source files and change `blurb.py` and `database.py`.
2. Create them on `zoid6`: needs a schema-limited backup first.
3. Mark as not deployed (current choice).

## Also noted

- `engine.__bed_token` exists on `zoid6` but has no source SQL file. It is
  listed only in `py/src/bbsengine6/backend/objects.py`.
- `www/bbsenginedotorg.sql` (`member`, `__release`, `__file`, `release`, `file`)
  is not deployed to `zoid6`.
- Migrations `migrate_message_reply.sql` and `migrate_rate_limit_window.sql`
  are applied to `zoid6` and `zoid6test`.
- `migrate_channel_private.sql` was removed from the source. It was applied to
  `zoid6` and `zoid6test`; its UPDATE was not idempotent, so it must not be
  re-created and re-run on `zoid6`.
