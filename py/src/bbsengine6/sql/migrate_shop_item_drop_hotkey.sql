-- Migration: shop.__shop_item carries no hotkey.
--
-- A key is menu UI, not shared item data. The Iron Works and market prompts select items by name and unique prefix
-- (tab completion), so the column, its check and its unique index are no longer used. Prices and stock are untouched.
--
-- Run by a role that owns shop (zoid6 or jam), after a backup. Not applied by checkclasses: an existing table is not
-- re-created, so this file is the only way its column is removed. Idempotent: each step checks the old state.
--
-- Run with ON_ERROR_STOP and one transaction, so a failure changes nothing:
--   psql -v ON_ERROR_STOP=1 -1 -d zoid6 -f migrate_shop_item_drop_hotkey.sql

-- The view shop.shop_item selects i.*, so Postgres will not drop the column under it. Drop the view, drop the column,
-- then recreate the view from shop_item_view.sql's definition (it follows the table's columns).
drop view if exists shop.shop_item;

alter table shop.__shop_item drop constraint if exists ck_shop_item_hotkey;
alter table shop.__shop_item drop constraint if exists __shop_item_hotkey_key;
alter table shop.__shop_item drop column if exists hotkey;

create view shop.shop_item as
    select
        i.*,
        timezone(currentmember.tz, i.dateupdated) as dateupdatedlocal
    from shop.__shop_item as i
    left outer join engine.__member as currentmember on (currentmember.loginid = current_user)
;

grant select on shop.shop_item to web, term, sysop;
