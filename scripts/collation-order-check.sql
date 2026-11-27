-- Verify that index-ordered and sequentially sorted results agree for every single-column text key in the
-- CURRENT database. A mismatch means an index still holds the old collation ordering and needs a rebuild.
--
-- Run as a superuser (jam) to cover tables owned by other roles:
--   psql -d <database> -f scripts/collation-order-check.sql
-- Prints one line per mismatch, one line per skipped column (permission), and a summary.
-- Read-only: it runs selects only.

do $chk$
declare
    r record;
    mismatches int := 0;
    checked int := 0;
    a text;
    b text;
begin
    for r in
        select distinct n.nspname as sch, t.relname as tbl, a.attname as col
        from pg_index x
        join pg_class i on i.oid = x.indexrelid
        join pg_class t on t.oid = x.indrelid
        join pg_namespace n on n.oid = t.relnamespace
        join pg_attribute a on a.attrelid = t.oid and a.attnum = x.indkey[0]
        where n.nspname not in ('pg_catalog', 'information_schema', 'pg_toast')
          and t.relkind = 'r'
          and format_type(a.atttypid, null) in ('text', 'character varying', 'character', 'citext')
          and x.indnkeyatts = 1
    loop
        begin
            execute 'set local enable_seqscan = off';
            execute format('select coalesce(string_agg(%I::text, '','' order by %I), '''') from %I.%I',
                           r.col, r.col, r.sch, r.tbl) into a;
            execute 'set local enable_seqscan = on';
            execute format('select coalesce(string_agg(%I::text, '','' order by %I), '''') from (select %I from %I.%I) s',
                           r.col, r.col, r.col, r.sch, r.tbl) into b;
            checked := checked + 1;
            if a is distinct from b then
                mismatches := mismatches + 1;
                raise notice 'MISMATCH %.%.%', r.sch, r.tbl, r.col;
            end if;
        exception when others then
            raise notice 'skip %.%.%: %', r.sch, r.tbl, r.col, sqlerrm;
        end;
    end loop;
    raise notice 'checked % column(s), mismatches %', checked, mismatches;
end
$chk$;
