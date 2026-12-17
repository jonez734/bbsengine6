# Shop: generic record and trade APIs

Status: implemented. The canonical contract is in [`../specs/shop.md`](../specs/shop.md).
This file replaces the early API sketch, whose `buy`/`sell` signature and standalone `insert()` /
`update()` methods were not the shipped contract.

## Record

- [x] `ShopRecord` is a validated dataclass for `shop.__shop`.
- [x] `ensure_shop(conn, moniker, bankaccount, modulepath, ownermoniker=None)` validates the existing Bank account,
  inserts idempotently, reads back the persisted row, and leaves commit/rollback to its caller.
- [x] No standalone `insert()` or generic `update()` is exposed; `ensure_shop()` is the supported creation path and Shop
  owner changes use the owner API.

## Items, stock, and trade

- [x] `shop.items.ensure_items(args, conn, shop, items)` ensures item catalog and per-shop stock rows idempotently.
- [x] `shop.stock` provides count, row lock, check, and apply helpers.
- [x] `shop.trade.buy()` / `sell()` lock and move Shop stock, validate the confirmed price, and call the game's coin-leg
  callback on the same connection. The Shop API never commits or rolls back.
- [x] Fixed prices come from `shop.__shop_item`; games may pass `price_resolver(conn, shop, item, direction)` for a
  contextual quote while keeping Shop stock under lock.
- [x] Refused prices, unavailable stock, player-stock refusals, and Bank failures leave Shop stock unchanged.
- [x] Trade ledger rows carry `shopmoniker` and use the shared Shop transaction types.

## Verification

- Tests: `py/tests/test_shop_record.py`, `test_shop_items_ensure.py`, `test_shop_stock.py`, `test_shop_trade.py`,
  `test_shop_ledger.py`, `test_shop_ledger_entries.py`, and `test_shop_restock.py`.
- Item-name completion and ambiguity confirmation belong to the game (for example, Empyre's Iron Works), not this generic
  database/API package.
