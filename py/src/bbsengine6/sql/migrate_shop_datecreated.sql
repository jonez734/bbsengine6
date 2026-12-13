-- Migration: shop.__shop records when a shop was created (datecreated), and shop.shop shows it in the viewer's timezone.
--
-- Existing shops have no creation time. They are backfilled from dateupdated, which is the earliest time this database
-- recorded for them. That is an approximation, not the true creation time, and it is marked as such here.
--
-- The view shop.shop selects s.*, so Postgres will not change the table under it. Drop the view, change the table,
-- then recreate the view. Idempotent: each step checks the old state. Run by a role that owns shop, after a backup,
-- in one transaction:
--   psql -v ON_ERROR_STOP=1 -1 -d zoid6 -f migrate_shop_datecreated.sql

drop view if exists shop.shop;

-- Add the column with no default, so existing rows are not stamped with today's time before the backfill.
alter table shop.__shop add column if not exists datecreated timestamptz;
update shop.__shop set datecreated = dateupdated where datecreated is null and dateupdated is not null;
update shop.__shop set datecreated = now() where datecreated is null;
-- New shops are stamped on insert (ensure_shop writes datecreated explicitly; this default covers any other insert).
alter table shop.__shop alter column datecreated set default now();

create view shop.shop as
    select
        s.*,
        timezone(currentmember.tz, s.dateupdated) as dateupdatedlocal,
        timezone(currentmember.tz, s.datecreated) as datecreatedlocal
    from shop.__shop as s
    left join engine.__member as currentmember on (currentmember.loginid = current_user)
;

grant select on shop.shop to web, term, sysop, member;
