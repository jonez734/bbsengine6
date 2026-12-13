-- shop.__shop_item: the items a shop sells, with their sale and buy-back prices. Items are shared across shops. No owner:
-- the owner belongs to the shop (shop.__shop). A key is menu UI, not item data, so there is no hotkey here.
create table if not exists shop.__shop_item (
    "moniker" citext not null primary key,
    "status" text,
    "dateupdated" timestamptz,
    "modulepath" text,
    "price" bigint,
    "buyprice" bigint
);

grant all on shop.__shop_item to web, term, sysop;
