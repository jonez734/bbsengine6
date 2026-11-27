-- Rebuild every collation-dependent index in the CURRENT database after the glibc collation change
-- (the OS moved from 2.42 to 2.44). Works on any database; generated from the catalog at run time.
--
-- Run as a superuser (jam), connected to the database to fix:
--   psql -d <database> -v ON_ERROR_STOP=1 -f scripts/collation-rebuild.sql
--
-- Each REINDEX is guarded, so an index that is absent is skipped. ON_ERROR_STOP halts at the first failure.
-- The version is NOT refreshed here. Refresh it only after this script completes with no errors:
--   alter database <database> refresh collation version;
--
-- Take a backup first. Run when the database is quiet. Re-running is safe.


-- Generate and run the rebuild for this database, from the catalog.
do $gen$
declare
    r record;
begin
    for r in
        select distinct n.nspname as schema_name, i.relname as index_name
        from pg_index x
        join pg_class i on i.oid = x.indexrelid
        join pg_class t on t.oid = x.indrelid
        join pg_namespace n on n.oid = t.relnamespace
        where n.nspname not in ('pg_catalog', 'information_schema', 'pg_toast')
          and exists (
              select 1 from pg_attribute a
              where a.attrelid = t.oid and a.attnum = any (x.indkey)
                and format_type(a.atttypid, null) in ('text', 'character varying', 'character', 'citext'))
        order by 1, 2
    loop
        execute format('reindex index %I.%I', r.schema_name, r.index_name);
        raise notice 'reindexed %.%', r.schema_name, r.index_name;
    end loop;
end
$gen$;
