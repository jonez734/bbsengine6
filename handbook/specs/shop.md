# bbsengine6 shop: record, owner, ledger

> Status: canonical for the shared Shop record, owner, ledger, item catalog, stock, and trade API. Game-specific Building
> and menu bindings remain with the game (for Empyre, `empyre.__building` and `empyre.__shop`). Updated for the
> context-price resolver and database helper contract.

A shop is named by its moniker. Nothing in `bbsengine6.shop` names a shop, so any game can use it for its own shops.

## The record

- `shop.__shop`: one row per shop. Columns that matter here: `moniker` (primary key), `bankaccount` (references
  `bank.__account`), `ownermoniker` (references `engine.__member`, null when unowned), `status`, `modulepath`,
  `datecreated` (when the shop was created), `dateupdated`.
- `shop.shop`: the view over the table, with `datecreatedlocal` and `dateupdatedlocal` in the viewer's timezone.
  A table created before `datecreated` existed is brought up to date by `checkbank` on install, which backfills
  `datecreated` from `dateupdated`. That backfill is an approximation; the true creation time was not recorded.

## Items and stock

- `shop.__shop_item`: the items any shop may sell. `moniker` (primary key), `status`, `price` (sale), `buyprice`
  (buy-back), `modulepath`, `dateupdated`. Items carry no owner and no key.
- `shop.__shop_storage`: how many of each item a shop holds. Primary key `(shopmoniker, itemmoniker)`; `shopmoniker`
  references `shop.__shop`, `itemmoniker` references `shop.__shop_item`, both cascade on update and delete. `count >= 0`.
- `shop.shop_item` and `shop.shop_storage`: the views, with `dateupdatedlocal` in the viewer's timezone.

There is no hotkey in the shared item record. A key is menu UI: a game's prompt or menu chooses its own keys. The
Iron Works item prompt uses tab completion and case-insensitive resolution: exact names win, then a prefix is accepted
only when unique. If an exact name is also a prefix of another catalog item, the prompt confirms that exact choice before
continuing; an ambiguous non-exact prefix lists its matches. Menu/listbox shortcuts are not Shop item hotkeys.

## Prices: two rules, documented on purpose

An item can have two prices in two places. They are different rules, and both are kept.

- **Shop (fixed).** `shop.__shop_item.price` is what a player pays the shop for one unit. It does not change with holdings.
  `buyprice` is what the shop pays a player for one unit bought back, and it is always lower than `price` (half, for the
  barbarian market). A sysop restock charges the shop's own account at `buyprice`, so restocking costs the shop what the shop
  would pay to buy the item back.
- **Market menu (scaled).** The barbarian market menu in empyre (`market.py`) charges `base + holding // divisor`, so the price
  rises with what the player already holds (grain: 12, and 14 at 100 held). This is a game rule for player-to-market trade. The
  base is the shop's `price`; the divisor lives in `market.py`.
- **API.** `market.getprices` reports the menu's scaled price for the caller's own holdings. It does not report the shop's fixed
  price; a client that needs the shop price reads `shop.__shop_item` directly.

Restock is not a purchase: it takes no price from the player and is never scaled.

## Modules

- `bbsengine6.shop.record`: `bank_account(conn, moniker)` and `owner(conn, moniker)`. Either returns `None` when the shop
  has no record. Reads use `database.query` executed through `database.execute`.
- `bbsengine6.shop.owner`: `assign(conn, shop, member, sysop, args=None)` and `clear(conn, shop, sysop, args=None)`. Sysop
  only. Membership and Shop reads use the database query helpers; owner changes use `database.update` on the caller's
  connection. The optional `args` supports configured engine-schema rewriting.
- `bbsengine6.shop.ledger`: `entries(conn, shop, limit)`, the shop's accounting log, newest first, read with
  `database.query`/`database.execute`.
- `bbsengine6.shop.stock`: `count`, `lock` (row lock for update), `check` and `apply`. A player's buy (`delta > 0`) takes
  stock out of the shop. Reads and locking use `database.query`/`database.execute`; `apply` is called under `lock` and
  writes the resulting count through `database.update` (with `commit=False`). `apply(..., args=None)` accepts optional DB
  args for schema-aware helpers.
- `bbsengine6.shop.restock`: `add(conn, shop, item, count, sysop, args=None)`. Sysop only; charges the Shop's BankService
  account at the item's buy-back price, then updates stock in the same transaction. It takes no player coins.
- `bbsengine6.shop.lib`: `ShopRecord` (a dataclass: moniker, bankaccount, modulepath, ownermoniker, status, datecreated,
  dateupdated; validates a non-empty moniker and bank account, and a status of `open` or `closed`) and
  `ensure_shop(conn, moniker, bankaccount, modulepath, ownermoniker=None)`. `ensure_shop` checks the bank account on the
  caller's connection with `database.query`/`database.execute`, inserts with `database.insert`, reads back the persisted
  row, never creates the account, and never commits.
- `bbsengine6.shop.items`: `ensure_items(args, conn, shop, items)`. Writes any shop's items and stock with on-conflict
  nothing, on the caller's connection. A negative stock is refused before any write; a failed write raises. Items carry
  no hotkey.
- `bbsengine6.shop.trade`: `buy` and `sell` for any shop by moniker. The shop's side only: locks stock, reads the item's
  fixed price (`price` for a buy, `buyprice` for a sell), refuses a price that moved since the player confirmed
  (`TradeRefused` with `price_changed`), checks and moves stock, then calls the caller's coin leg. A refused leg leaves
  stock unchanged. The coin movement belongs to the game. A caller may pass an optional `price_resolver(conn, shop,
  item, direction)` for contextual prices; the item still needs an open price row, the resolver runs under the stock lock,
  and the caller must lock any additional rows its quote depends on before invoking Shop trade. The resolved unit is
  compared with the player's confirmed unit using the same price-change refusal.
- `bbsengine6.shop.office`: a runmodule module (`init`, `access`, `buildargs`, `main`). Run it with
  `runmodule(args, "shop.office", packagename="bbsengine6", shop=, player=, pool=)`. `main(args, shop=, player=, member_table=)`.
  `buildargs` returns `None`: the office takes no command-line arguments. R restock (sysop), L ledger, I inventory,
  O owner (sysop), X back. The owner's completer draws from `member_table`, which defaults to `engine.__member`. A game
  passes its own player table, so bbsengine6 names no game table.

The Office may also receive an optional `owner_sync(conn, shop, owner)` callback. It runs in the same transaction after
the shared Shop owner change; a refusal rolls the Shop change back. This lets a game synchronize a parent Building
without making the generic Shop package depend on that game's schema.

## Database helper contract

- Reads and row-locking queries are built with `database.query(...)` and run with `database.execute(cur, query)`. Use
  `$schema.table` for identifiers and `:name` for values; pass `args=` when `$engine.*` must follow a configured engine
  schema.
- Inserts use `database.insert(..., conn=conn, commit=False)`. Idempotent seed rows use `on_conflict="nothing"` with the
  matching conflict columns.
- Ordinary row changes use `database.update(..., conn=conn, commit=False)`. Stock updates lock/read the row first and then
  update the calculated count through that helper.
- A Shop module never commits or rolls back a caller-provided transaction. The trade caller coordinates Shop stock and
  its BankService coin leg on the same connection. Atomic arithmetic (for example `balance = balance + amount`) remains a
  single `database.execute` of a `database.query`; it must not become a read-then-write balance replacement.

These APIs accept dict or tuple cursor rows and leave the transaction boundary to the caller.

## Empyre Building extension

The generic bbsengine6 Shop tables do not depend on Empyre. Empyre's domain requires every Empyre Shop to be a Building:

- `empyre.__building` is the canonical Empyre identity for kind, game-world location, owner, and bank-account moniker.
- `empyre.__shop` is the Empyre Shop/menu binding and references both `shop.__shop` and `empyre.__building` by moniker.
  Its `location` is the menu/routing location; it is distinct from the Building's game-world location.
- For an Empyre Shop, `shop.__shop.bankaccount` and `ownermoniker` mirror the Building values because the shared Shop API
  requires them. Empyre reads canonical account/owner values through its Building API and synchronizes the mirrors in the
  same transaction. Startup reports a mismatch rather than silently choosing one.
- A non-Shop Empyre Building (such as the Sawmill) has no shared Shop record, but its account and coin movements still use
  `BankService`; when it trades with a Shop, that Shop's stock is handled through this API.

Other BBS applications may continue to create generic Shop records without any Empyre Building row.

## Menu layer (a game's menu over the generic office)

A game's menu does not re-implement the office. It calls the generic office through one function, names its own shop,
and reports a refusal. The Iron Works does this in `run_office` (empyre `town/ironworks/string_menu.py`):

    res = runmodule(args, "shop.office", packagename="bbsengine6", shop="ironworks", player=player, pool=pool)
    if res is not True:
        show the refusal reason from the module check

To give another shop an office, paste the function with that shop's moniker. See `module.md` (Running a module from
another package) for the naming rule.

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

- The town row `empyre.__shop` (location, status, menu module path): the game's own table. empyre keeps it as menu wiring.
- The Iron Works menu, its item prompt and its seeding from `zoid6.json`: empyre.

Tests: `py/tests/test_shop_owner.py`, `test_shop_record.py`, `test_shop_ledger_entries.py`, `test_shop_ledger.py`,
`test_shop_stock.py`, `test_shop_restock.py`, `test_shop_office.py`, `test_shop_items_stock_schema.py`.
