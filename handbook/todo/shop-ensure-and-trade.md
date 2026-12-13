# shop: generic record and trade

Spec: [`../specs/shop.md`](../specs/shop.md). bbsengine6 owns the generic shop code; empyre
keeps its town row and menu data. Settled: empyre references shop, never the reverse.
bbsengine6 never creates bank accounts; the caller does.

## 1. ShopRecord and ensure_shop (lib.py)

Tests first:

- [x] `ShopRecord` rejects an empty moniker
- [x] `ShopRecord` rejects a status outside the allowed set (`open`, `closed`)
- [x] `ShopRecord.from_row` reads a dict row and a tuple row
- [ ] `insert(conn)` writes one row (not yet a separate function; `ensure_shop` writes it)
- [x] `ensure_shop` on an existing moniker changes nothing (on conflict do nothing)
- [ ] `update(conn, **changes)` writes only the changed fields and sets `dateupdated`
- [ ] `ensure_shop(conn, moniker, bankaccount, modulepath, ownermoniker=None, status="open")` creates the row if missing and is idempotent
- [x] `ensure_shop` does not create a bank account (test: no `bank.__account` row written)

Code:

- [x] rewrite `py/src/bbsengine6/shop/lib.py` as a `@dataclass` `ShopRecord` (fields: moniker, bankaccount, modulepath, ownermoniker, status, dateupdated)
- [x] follow `empyre/src/empyre/services/player.py` for the dataclass style
- [x] `ensure_shop` and `insert` share one SQL path

## 2. trade (trade.py)

Tests first (seed their own `shop.__shop`, `shop.__shop_item`, `shop.__shop_storage` rows):

- [ ] `buy` charges `shop.__shop_item.price` and moves the item from stock
- [ ] `sell` pays `shop.__shop_item.buyprice` and adds the item to stock
- [ ] `sell` is refused when the shop's account cannot pay (no partial write)
- [ ] `buy` is refused when stock is zero
- [ ] a trade writes one ledger row with `shopmoniker` set (shop trade types require it)
- [ ] a trade leaves stock and balances consistent on failure (rollback)

Code:

- [ ] `py/src/bbsengine6/shop/trade.py` with `buy(conn, shop, item, playermoniker, count)` and `sell(...)`
- [ ] use `stock.py` for the locked stock check and apply, and `trade_core` for the coin legs
- [ ] prices read from `shop.__shop_item` only

## Verify

- [ ] bbsengine6 suite passes
- [ ] commit each part separately with explicit paths
