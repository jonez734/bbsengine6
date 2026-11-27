-- Refresh zoid6's collation version after an OS glibc upgrade (database built against 2.42, OS now 2.44).
--
-- PostgreSQL does not reorder stored data when the collation version changes. Indexes built with the old
-- collation can return wrong results, so the rebuild must come BEFORE the version is refreshed. Then the
-- refresh records the new version and clears the warning.
--
-- Run as a superuser (jam). Take a backup first. The REINDEX takes locks on each index; run during a quiet period.
--
-- Step 1: list the indexes that depend on the collation (run this first; the output is the rebuild list).
select n.nspname::text || '.' || i.relname::text as index_name,
       t.relname::text as table_name
from pg_index x
join pg_class i on i.oid = x.indexrelid
join pg_class t on t.oid = x.indrelid
join pg_namespace n on n.oid = t.relnamespace
where n.nspname not in ('pg_catalog', 'information_schema', 'pg_toast')
  and exists (
      select 1 from pg_attribute a
      where a.attrelid = t.oid and a.attnum = any (x.indkey)
        and format_type(a.atttypid, null) in ('text', 'character varying', 'character', 'citext'))
order by 1;

-- Step 2: rebuild each collation-dependent index. Generated from the catalog, so the list cannot drift.
-- Generate the statements, review them, then run them:
--   psql -At -d zoid6 -f scripts/collation-refresh.sql > rebuild.sql   (step 2 output is the rebuild list)
--   psql -d zoid6 -v ON_ERROR_STOP=1 -f rebuild.sql
select format('reindex index %I.%I;', n.nspname, i.relname)
from pg_index x
join pg_class i on i.oid = x.indexrelid
join pg_class t on t.oid = x.indrelid
join pg_namespace n on n.oid = t.relnamespace
where n.nspname not in ('pg_catalog', 'information_schema', 'pg_toast')
  and exists (
      select 1 from pg_attribute a
      where a.attrelid = t.oid and a.attnum = any (x.indkey)
        and format_type(a.atttypid, null) in ('text', 'character varying', 'character', 'citext'))
order by 1;

-- Step 3: refresh the recorded collation version, only after every index above is rebuilt.
alter database zoid6 refresh collation version;

-- Step 4: check. Expect no output from the first query and an empty collation mismatch.
select datname, datcollversion from pg_database where datname = 'zoid6';

-- Test record (zoid6test, 2026-11): the generated rebuild ran for every index opencode owns. Two indexes are
-- owned by jam and zoid6, so the live run must be done as jam (superuser). Run it there, not as opencode.
