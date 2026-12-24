# bbsengine6 bank: ledger, units, and conversion

> Status: canonical for accounts, balance moves, ledger writes, transfer requests, and `exchange`. Per-account currency is
> built (`bank.__account.currency`, `set_currency`). Multi-currency conversion (the last section) is a requirement, not
> built. Bank persistence uses bbsengine6 database helpers and caller-owned transaction boundaries.

This spec covers the bank ledger, what a balance means, the `exchange` operation, and what a
multi-currency bank would need. Authorization of bank requests (who may call which operation) is
in [auth-bank.md](./auth-bank.md).

## The ledger

- `bank.__account`: one row per moniker. Columns that matter here: `id`, `moniker`, `balance`
  (numeric), `minbalance`, `maxtransfer`, `overdraft_limit`, `attrs` (jsonb), `created`.
- `bank.__transaction`: one row per balance change. `accountid`, `amount` (always a positive
  number), `transactiontype` (a label such as `credit`, `debit`, `exchange_out`, `exchange_in`),
  `description`, `membermoniker`.
- `bank.__transfer`: a transfer **request** that needs approval before anything moves.

**Each account has a currency.** `bank.__account.currency` is `citext not null default 'credits'`. The
currencies in use are `credits` (the system pool, `zoid6_bank`, and `jam`, which is shared by casino and empyre),
`coins` (empyre's accounts, its shops and its buildings) and `tokens` (casino's accounts). `set_currency` sets an
account's currency; it refuses an unknown currency and leaves an account already in that currency alone.
Whole numbers only. Every operation that changes `balance` writes a `__transaction` row, with the amount as a
positive number and the direction in `transactiontype`.

## Database helper and transaction contract

- Account, transfer, and ledger reads use `database.query(...)` and
  `database.execute(cur, query)`. Schema-qualified identifiers use `$schema.table`; named values use `:name`. Pass
  `args=` for `$engine.*` queries when the engine schema is configured.
- Row creation and ledger writes use `database.insert(..., conn=conn, commit=False)`. Idempotent account creation uses
  `on_conflict="nothing"`; the caller rereads the account through the helper query on the same connection.
- Simple field writes use `database.update(..., conn=conn, commit=False)`. `return_count=True` is available when a caller
  must know how many rows a guarded update actually changed.
- Balance arithmetic remains a single atomic `database.execute(cur, database.query(...))` statement with a guarded
  `WHERE` and `RETURNING`. Do not replace it with a read-then-write value update: concurrent BankService calls must not
  overwrite each other.
- A passed `conn` is the caller's transaction: BankService does not commit it. Shop, Building, and install callers use
  that to combine balance changes and their related stock/record writes atomically. When BankService opens its own
  connection, it owns that transaction.
- A Shop-originated ledger row carries `shopmoniker`; non-Shop bank activity leaves it null. The generic Bank module
  does not depend on Empyre or any other game's Building schema.

### Empyre Buildings and Shops

Every Empyre Shop is a Building with an optional Shop capability. `empyre.__building.bankaccount` is the canonical account
moniker; the shared `shop.__shop.bankaccount` value mirrors it for generic Shop compatibility. Empyre's Building API
creates/ensures the account through the Bank account API and verifies the Shop mirror. `BankService` still owns all
balance changes and ledger writes.

- Sawmill is a Building without a Shop capability. Its seed is a one-time `building_seed` transfer from `zoid6_bank` to
  its coins account. Its production transaction uses the Building account as the buyer and the Market Building account
  as counterparty while `bbsengine6.shop.stock` moves Market inputs/outputs.
- Market and Iron Works are Buildings with Shop capabilities. Their one-time floats come from `empyre_bank`; trades use
  shared Shop price/stock rules and BankService on the same connection.
- Rerunning install must neither recreate Building accounts nor repeat seed/float transfers. The ledger marker is the
  idempotency guard; a low operating balance is not evidence that seeding should repeat.

Conversion between currencies is not in the ledger. The credit-to-coin rate used to seed a building is a config key
(`bank.credit_to_coin_rate` in empyre.json), applied by the game when it funds an account.

## Operations

| Operation | Moves value? | Notes |
|---|---|---|
| `add_funds` / `remove_funds` | yes, one account | Writes one transaction row. Refuses non-positive amounts. |
| `allocate` | yes, two accounts | System-initiated move; both accounts must have the same currency. Refuses a currency mismatch before writing. |
| `transfer` | no, creates a request | Needs `approve_transfer`. Request and approval require equal account currencies; mismatch is refused before balance writes. |
| `exchange` | yes, two accounts | Converts between credits and tokens at a fixed ratio, in one transaction. |

### Install funding: `install_app_account`

```
BankService.install_app_account(app, amount, *, pool, **kwargs)
```

Funds `<app>_bank` from `pool` with `amount`, once. `pool` is required: each game names its own pool, and the
bank names none. Install code only; a game's runtime does not call it.

- **Funded once, by ledger.** The marker is the install's allocation row for that account: a `__transaction` on
  `<app>_bank` with `transactiontype = 'allocate_in'` and a description `allocate from <pool>: <app> install`.
  If that row exists, the call returns `skipped` and moves nothing, whatever the balance is.
- **The balance is not a target.** An app spends from its account (shop floats, the sawmill), so a low balance is not
  a shortfall. Topping up to the allocation re-draws the pool and creates money on every rerun. This is the rule the
  earlier "fund to the balance" version broke.
- A missing or empty account with no marker is funded with the full `amount`.
- A refused allocation is reported with its message, not hidden.
- `allocate` writes both legs in one transaction: `allocate_out` on the pool and `allocate_in` on the receiving
  account, with the descriptions above. Both accounts must have the same `currency`; a mismatch is refused before either
  balance or the ledger changes. Use `exchange` for a supported conversion (credits/tokens), not `allocate`. The marker matches the receiving leg's description.

The pool itself follows the same rule in zoid6 (`zoid6 --install`): it is issued once, marked by its `issue` row
with the description `zoid6 install: initial pool`, and a drawn-down pool is not re-issued.

## Legacy member credits migration

`engine.__member.credits` is legacy. After authentication, the caller invokes the member migration helper to move it into
the exact-moniker bank account on the caller's transaction. This is not the
explicit, owner-run database bootstrap in `bbsengine6.startup.main`:

- Positive legacy credits are added to the account, then the member column is set to NULL.
- A zero legacy value receives the caller-configured initial bank amount from the caller-named pool, then is set to NULL.
- NULL means migration complete; reruns move nothing. A missing account may be created empty when credits are already NULL.
- The account write and clearing the member field are atomic. If the bank operation fails, the transaction rolls back and
  the legacy value remains for a later retry.

bbsengine6 names neither the pool nor the initial amount. The authenticated application supplies them. The generic member
add flow writes credits as NULL and creates the bank account using the active app's configured bank starting balance.

### `exchange`

```
BankService.exchange(moniker, amount, *, to, ratio=(num, den), token_moniker)
```

- `to="tokens"`: debit `amount` credits from `moniker`; credit `amount * num / den` tokens to
  `token_moniker`.
- `to="coins"`: debit `amount` tokens from `moniker`; credit `amount * den / num` credits to
  `token_moniker`.
- `ratio` is `(num, den)`: `num` tokens for every `den` credits. Both are positive integers, and the
  **caller** supplies the ratio. The bank does not hold a rate.
- `amount` must be a positive integer.
- The result must be a whole number. If `amount * num` (or `amount * den`) is not divisible, the call
  is refused with no change. There is no rounding.
- Both account rows are locked `FOR UPDATE` in ascending `id` order, so two opposing exchanges cannot
  deadlock. Every check runs before any write. Both sides log an `exchange_out` / `exchange_in` row.
- The token side is named by `token_moniker`. The bank does not depend on any project's table.

Callers own their rates. `empyre.player.EXCHANGE_RATIO` is empyre's rate for its coins against
the bank's tokens; casino's per-player rate is `casino.__bank_player.ratio_num / ratio_den`.
The ledger side of every exchange is a credit balance, so "credits" is the name the bank uses.

## Why exchange is not a transfer

`transfer` is a request that waits for approval, so it is the right tool for moving value between
players. `exchange` converts between units immediately and is the only operation that changes two
accounts in one call. The two never share a code path, so an unapproved transfer cannot move tokens.

## Future: more than one currency

The bank will need to accept currencies beyond coins and tokens (for example BTC or ETH). That is a
requirement, not a current feature. A multi-currency design needs three things the bank does not have:

1. **A currency identity on every balance.** Done: `bank.__account.currency` (see above). Each account is one
   currency, and a balance is only meaningful with its currency. Conversion still needs the rate source below.

2. **A rate source, recorded.** A fixed ratio is a constant the caller owns. A market price changes,
   so a conversion must reference a specific rate that was in effect at a specific time. The rate
   record needs: the pair (`from_currency`, `to_currency`), the price, its timestamp, and its source.
   A conversion stores the rate it used, so it can be audited. Policy for stale rates (refuse, or
   use the last known, with a limit) is decided before the feed is built.

3. **Precision and rounding per currency.** Coins and tokens are whole numbers, so the whole-number
   rule is exact. Crypto has its own precision (satoshis, wei) and market prices are decimals, so
   most real conversions are not whole. The rounding policy (round down, round to nearest, or
   refuse) and the minimum unit per currency must be fixed before the arithmetic is written. The
   current `exchange` rule (refuse non-whole results) is the strictest choice and remains correct for
   fixed-ratio units.

### Proposed order

1. Add the currency column (or per-currency accounts) and keep every existing row as the current
   unit. No behaviour change.
2. Add a rate record table with the fields in (2), and an operator or feed writer. No conversion yet.
3. Generalise `exchange` to take a rate record and a rounding policy, with the fixed-ratio case as
   one policy. Existing callers keep the whole-number rule.
4. Add the market-rate source and its staleness policy.

Each step is independently shippable and testable. Step 3 must not change any existing caller's result.

## Open questions

- The ledger's unit is credits (recorded here). Naming it `currency = 'credits'` is step 1 of the
  currency migration.
- Should a conversion to crypto be a separate operation (`convert`) or the same `exchange` with a
  currency argument? Using one operation keeps the audit trail in one place.
- Who may set a fixed rate, and where is that authority recorded? Today empyre's constant is code,
  which is reviewed. A stored rate needs an access rule and an audit row.
