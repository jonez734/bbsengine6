# raw SQL to database.insert / update / upsert: bbsengine6 scan

Companion to `empyre/handbook/todo/raw-sql-to-database-helpers.md`. The helper limits are the same (see that file).

## Classification of bbsengine6 src (production)

### A. Convertible now (single row, no conflict clause, single key, caller's conn)

- [ ] `shop/owner.py` (2): `update shop.__shop set ownermoniker ... where moniker` (single key, caller's conn)
- [ ] `services/member.py` (3), `member/lib.py` (1), `services/channel.py` (2), `blurb.py` (1): review each. Convert
      only the single-row, single-key writes; leave any that rely on a multi-row or conditional `where`.

### B. Needs a helper extension first

- [ ] `on conflict ... do nothing` / `do update` writes in `bank/account.py` (`get_or_create`, `ensure`),
      `shop/lib.py` (`ensure_shop`), `shop/stock.py`, `shop/restock.py`. Needs `insert(..., on_conflict=...)`.
- [ ] guarded updates: `bank/account.py` `set_currency` (`... and currency <> %s`), `bank/bank.py` `update_settings`.
      Needs a `where` option on `update()`.
- [ ] ledger and transfer writes: `bank/bank.py` (14 statements), `bank/transfer.py` (9), `bank/transaction.py` (1),
      `bank/bank.py` `allocate` (multi-row `values`). Keep raw, or add `insert_many()`. Do not change ledger logic in
      this pass.

### C. Not row writes (leave as they are)

- `backend/checkengine.py`: `CREATE SCHEMA`, `ALTER SCHEMA ... OWNER`.
- `backend/checkwebserverrole.py`: `GRANT member TO "www-data"`.
- `database.py` `createschema` (`CREATE SCHEMA`).
- `pgrole.py`, `console/showpgrole.py`, `console/member.py`: role and grant administration.
- `password_cipher/storages/postgresql.py`: its own table, kept with the cipher module.

### D. Examples and tools (not production)

- `examples/notify_handler.py`, `tk/member.py`, `io/echo.py`, `io/getch.py`: review only if they run in production.
  `io/echo.py` and `io/getch.py` match on text, not on a write; confirm and skip.

## Safety rules

- Same as the empyre file: a write that must stop the caller on failure cannot use `update()` on the pool path,
  because it returns `False` without raising. Use a passed `conn` and check the result, or raise.
- Ledger and money writes (`bank/*`) are the highest risk. Do not convert them in the same pass as anything else.

## Status

- [ ] scan complete (this file)
- [ ] A converted (shop/owner.py, then the member and channel single-row writes after review)
- [ ] B helper extension (`on_conflict`, `where`) with tests
- [ ] B converted
- [ ] ledger writes reviewed separately
