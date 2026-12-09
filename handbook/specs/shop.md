# bbsengine6 shop: record, owner, ledger

> Status: canonical for the shared shop record, its owner, and its ledger. Stock, restock and the office are not here:
> they belong to the game that owns the items (empyre), and stay there until the item tables are decided.

A shop is named by its moniker. Nothing in `bbsengine6.shop` names a shop, so any game can use it for its own shops.

## The record

- `shop.__shop`: one row per shop. Columns that matter here: `moniker` (primary key), `bankaccount` (references
  `bank.__account`), `ownermoniker` (references `engine.__member`, null when unowned), `status`, `modulepath`,
  `dateupdated`.
- `shop.shop`: the view over the table, with `dateupdatedlocal` in the viewer's timezone.

## Modules

- `bbsengine6.shop.record`: `bank_account(conn, moniker)` and `owner(conn, moniker)`. Either returns `None` when the shop
  has no record.
- `bbsengine6.shop.owner`: `assign(conn, shop, member, sysop)` and `clear(conn, shop, sysop)`. Sysop only.
- `bbsengine6.shop.ledger`: `entries(conn, shop, limit)`, the shop's accounting log, newest first.

All three take a connection from the caller, accept dict or tuple rows, and leave commit to the caller.

## Owner

The owner must be an engine member. `shop.__shop.ownermoniker` references `engine.__member`, and `assign` checks the
name is a member before writing. A name that is not a member is refused with `no member named <name>`. A non-sysop
gets `only a sysop may change a shop's owner` and nothing is written.

The owner is not the same thing as an empyre player. A game that wants its players as owners must make them members first.

## Ledger

A shop's ledger is `bank.__transaction` rows whose `shopmoniker` is the shop. The column is nullable and references
`shop.__shop`. Shop transaction types (`shop_purchase`, `shop_sale`, `shop_buyback`) require it. Non-shop rows (trades,
casino, deposits) keep it null.

`entries` filters on the shop column, not the account. Two shops on one bank account therefore keep separate logs.

## Not here

- Stock and prices (`empyre.__shop_storage`, `empyre.__shop_item`): empyre.
- Restock and the office menu: empyre (`empyre/shop/`), which takes a moniker and calls into this package.

Tests: `py/tests/test_shop_owner.py`, `test_shop_record.py`, `test_shop_ledger_entries.py`, `test_shop_ledger.py`.
