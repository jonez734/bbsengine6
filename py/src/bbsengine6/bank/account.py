from typing import Any, Dict, Optional

from bbsengine6 import database

DEFAULT_CURRENCY = "credits"


class Account:
    """Bank account for a member."""

    DEFAULT_CURRENCY = DEFAULT_CURRENCY

    def __init__(self, args: Any):
        self.args = args

    def get_or_create(self, moniker: str, initial_balance: int = 0, **kwargs) -> Dict[str, Any]:
        """Get the account, or create it with ``initial_balance`` and the column default currency.

        CONN_POOL_PATTERN: a ``conn`` in kwargs is the only session used; nothing is committed here, so the caller's
        transaction keeps the row. Without one, a session comes from database.connect(args, **kwargs).
        """
        with database.connect(self.args, **kwargs) as conn:
            return self._get_or_insert(conn, moniker, initial_balance, currency=None)

    def ensure(self, moniker: str, *, currency: str, balance: int = 0, **kwargs) -> Dict[str, Any]:
        """Create the account with an explicit currency if it is missing; an existing account is returned unchanged.

        Validation runs before any SQL: a non-empty moniker, a currency in CURRENCIES, and a balance of zero or more.
        An existing account keeps its currency and balance (no update). CONN_POOL_PATTERN as for get_or_create.
        """
        if not isinstance(moniker, str) or not moniker.strip():
            raise ValueError("an account needs a moniker")
        if currency not in self.CURRENCIES:
            raise ValueError(f"unknown currency {currency!r}; expected one of {self.CURRENCIES}")
        if not isinstance(balance, int) or balance < 0:
            raise ValueError(f"account {moniker!r} opening balance must be a whole number of zero or more")
        with database.connect(self.args, **kwargs) as conn:
            return self._get_or_insert(conn, moniker, balance, currency=currency)

    def _get_or_insert(self, conn, moniker: str, balance: int, currency) -> Dict[str, Any]:
        row = self.get(moniker, conn=conn)
        if row:
            return row
        values = {"moniker": moniker, "balance": balance}
        if currency is not None:
            values["currency"] = currency
        database.insert(
            self.args,
            "bank.__account",
            values,
            primarykey="id",
            returnid=False,
            on_conflict="nothing",
            conflict="moniker",
            conn=conn,
            commit=False,
            raise_on_error=True,
        )
        created = self.get(moniker, conn=conn)
        if created is None:
            raise RuntimeError(f"account {moniker} could not be created")
        return created

    def get(self, moniker: str, **kwargs) -> Optional[Dict[str, Any]]:
        """Get account by moniker. CONN_POOL_PATTERN: a conn in kwargs is the only session read on."""
        with database.connect(self.args, **kwargs) as conn, database.cursor(conn) as cur:
            database.execute(cur, database.query(
                "SELECT * FROM bank.__account WHERE moniker = :moniker",
                moniker=moniker,
            ))
            row = cur.fetchone()
            if row:
                return self._row_to_dict(row)
            return None

    def get_by_id(self, account_id: int) -> Optional[Dict[str, Any]]:
        """Get account by ID."""
        with database.connect(self.args) as conn, database.cursor(conn) as cur:
            database.execute(cur, database.query(
                "SELECT * FROM bank.__account WHERE id = :account_id",
                account_id=account_id,
            ))
            row = cur.fetchone()
            if row:
                return self._row_to_dict(row)
            return None

    def get_balance(self, moniker: str) -> int:
        """Get current balance for an account."""
        account = self.get(moniker)
        return int(account["balance"]) if account else 0

    def update_balance(self, moniker: str, new_balance: int) -> bool:
        """Update account balance. True when an account with that moniker exists and was written."""
        with database.connect(self.args) as conn:
            if not self.get(moniker, conn=conn):
                return False
            return database.update(self.args, "bank.__account", None, {"balance": new_balance},
                                   conn=conn, where={"moniker": moniker}, raise_on_error=True) is True

    # The currencies the bank supports. The schema default is DEFAULT_CURRENCY.
    CURRENCIES = ("credits", "coins", "tokens")

    def set_currency(self, moniker: str, currency: str, **kwargs) -> Dict[str, Any]:
        """Set one account's currency. Idempotent: an account already in ``currency`` is left alone. Refuses an unknown
        currency before writing. A caller-supplied ``conn`` is used as-is and is never committed here."""
        if currency not in self.CURRENCIES:
            raise ValueError(f"unknown currency {currency!r}; expected one of {self.CURRENCIES}")
        with database.connect(self.args, **kwargs) as conn:
            account = self.get(moniker, conn=conn)
            if account is None:
                return {"success": False, "moniker": moniker, "currency": currency, "changed": 0,
                        "message": "account not found"}
            changed = database.update(self.args, "bank.__account", None, {"currency": currency},
                                      conn=conn, commit=False, where={"moniker": moniker},
                                      where_not={"currency": currency}, raise_on_error=True)
            return {"success": True, "moniker": moniker, "currency": currency,
                    "changed": 1 if changed and account["currency"] != currency else 0}

    def update_settings(self, moniker: str, **settings) -> Optional[Dict[str, Any]]:
        """Update account settings (minbalance, maxtransfer, attrs). A passed conn is used and left to its caller."""
        connection_kwargs = {key: settings.pop(key) for key in list(settings)
                             if key in ("conn", "pool", "auto_commit")}
        allowed = {"minbalance", "maxtransfer", "attrs"}
        updates = {k: v for k, v in settings.items() if k in allowed}

        if not updates:
            return self.get(moniker, **connection_kwargs)

        commit = connection_kwargs.pop("auto_commit", True)
        with database.connect(self.args, **connection_kwargs) as conn:
            current = self.get(moniker, conn=conn)
            if current is None:
                return None
            if database.update(
                self.args,
                "bank.__account",
                None,
                updates,
                where={"moniker": moniker},
                conn=conn,
                commit=commit,
                raise_on_error=True,
            ) is not True:
                return None
            return self.get(moniker, conn=conn)

    def _row_to_dict(self, row: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "moniker": row["moniker"],
            "balance": int(row["balance"]) if row["balance"] else 0,
            "minbalance": int(row["minbalance"]) if row["minbalance"] else 0,
            "maxtransfer": int(row["maxtransfer"]) if row["maxtransfer"] else 1000,
            "attrs": row["attrs"] or {},
            "created": row["created"],
            "currency": row.get("currency", "credits"),
        }


def has_pool(args: Any, pool: str, **kwargs: Any) -> bool:
    """True when the named pool account exists and holds a balance above zero.

    Generic: the caller names the pool, so no game's account is assumed. CONN_POOL_PATTERN: a ``conn`` in kwargs is the
    only session read. Install prechecks use it before any seed is written, so a missing pool stops the install early.
    """
    if not isinstance(pool, str) or not pool.strip():
        raise ValueError("has_pool needs a pool account name")
    row = Account(args).get(pool, **kwargs)
    return row is not None and int(row["balance"]) > 0


def set_currency_guarded(args: Any, conn: Any, accounts, currency: str) -> Dict[str, Any]:
    """Set each named account to ``currency``, changing only the accounts that differ. On the caller's ``conn``.

    Generic: the caller names the accounts and the currency. Nothing is committed here; the caller owns the transaction,
    so an install that fails later undoes this with the rest. An unknown currency is refused before any write.
    """
    if currency not in Account.CURRENCIES:
        raise ValueError(f"unknown currency {currency!r}; expected one of {Account.CURRENCIES}")
    names = list(accounts)
    changed = 0
    account = Account(args)
    for name in names:
        current = account.get(name, conn=conn)
        if current is None or current["currency"] == currency:
            continue
        rows = database.update(
            args,
            "bank.__account",
            None,
            {"currency": currency},
            where={"moniker": name},
            where_not={"currency": currency},
            conn=conn,
            commit=False,
            return_count=True,
            raise_on_error=True,
        )
        if isinstance(rows, int):
            changed += rows
    return {"success": True, "currency": currency, "accounts": len(names), "changed": changed}
