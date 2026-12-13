-- shop.__shop: a shop's record, shared by every game. A shop names its bank account and an owner (any engine member).
-- Items, prices, and stock belong to the game that sells them (empyre keeps its own). The ledger's shopmoniker refers here.
create schema if not exists shop;

create table if not exists shop.__shop (
    "moniker" citext not null primary key,
    "bankaccount" citext not null constraint fk_shop_bankaccount references bank.__account(moniker) on update cascade,
    "ownermoniker" citext constraint fk_shop_owner references engine.__member(moniker) on update cascade on delete set null,
    "status" text not null default 'open',
    "modulepath" text,
    "datecreated" timestamptz default now(),
    "dateupdated" timestamptz default now()
);

grant usage on schema shop to web, term, sysop;
grant select on shop.__shop to web;
grant all on shop.__shop to term, sysop;
