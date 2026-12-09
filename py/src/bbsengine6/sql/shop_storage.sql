-- shop.__shop_storage: how many of each item a shop holds. Keyed to the shared shop record (shop.__shop) and the item
-- table. Deleting a shop or an item removes its stock rows.
create table if not exists shop.__shop_storage (
    "shopmoniker" citext not null references shop.__shop(moniker) on update cascade on delete cascade,
    "itemmoniker" citext not null references shop.__shop_item(moniker) on update cascade on delete cascade,
    "count" bigint not null default 0 check ("count" >= 0),
    "dateupdated" timestamptz,
    "modulepath" text,
    primary key ("shopmoniker", "itemmoniker")
);

grant all on shop.__shop_storage to term, sysop;
grant select on shop.__shop_storage to term, web, sysop;
