-- shop.__shop_item: the items a shop sells, with their sale and buy-back prices and a hotkey. Items are shared across
-- shops, so the hotkey is unique across all of them. No owner: the owner belongs to the shop (shop.__shop).
create table if not exists shop.__shop_item (
    "moniker" citext not null primary key,
    "status" text,
    "dateupdated" timestamptz,
    "modulepath" text,
    "price" bigint,
    "buyprice" bigint,
    "hotkey" char(1) constraint ck_shop_item_hotkey check ("hotkey" ~ '^[0-9A-F]$'),
    unique ("hotkey")
);

grant all on shop.__shop_item to web, term, sysop;
