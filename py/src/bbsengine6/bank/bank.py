import logging
from typing import Any, Dict, List

from ..util import logentry
from .account import Account
from .transaction import Transaction
from .transfer import Transfer


#: Balance a new member's bank account starts with (bed.json: bank.starting_balance).
DEFAULT_STARTING_BALANCE = 100

_CONFIG: dict = {"starting_balance": DEFAULT_STARTING_BALANCE}


def configure(*, starting_balance: int = DEFAULT_STARTING_BALANCE) -> None:
    """Set the bank policy. Called at startup from bed.json (bank.starting_balance).

    Must be a non-negative integer. A bool is refused even though it is an int subclass.
    """
    if isinstance(starting_balance, bool) or not isinstance(starting_balance, int):
        raise ValueError("bank.starting_balance must be an integer")
    if starting_balance < 0:
        raise ValueError("bank.starting_balance must be >= 0")
    _CONFIG["starting_balance"] = starting_balance


def get_starting_balance() -> int:
    """The balance a new bank account starts with."""
    return _CONFIG["starting_balance"]


class BankService:
    """Main bank service combining account, transaction, and transfer operations."""

    def __init__(self, args: Any):
        self.args = args
        self.account = Account(args)
        self.transaction = Transaction(args)
        self.transfer_obj = Transfer(args)

    def get_balance(self, moniker: str, **kwargs) -> int:
        """Get account balance. CONN_POOL_PATTERN: a conn in kwargs is the only session read on."""
        if kwargs.get("conn") is None:
            return self.account.get_balance(moniker)
        account = self.account.get(moniker, **kwargs)
        return int(account["balance"]) if account else 0

    def add_funds(
        self,
        moniker: str,
        amount: int,
        transaction_type: str = "credit",
        description: str = "",
        member_moniker: str = "",
        conn: Any = None,
        shopmoniker: str | None = None,
    ) -> Dict[str, Any]:
        """Add funds to an account.

        Args:
            moniker: Account owner moniker.
            amount: Positive integer amount to credit.
            transaction_type: Transaction type label.
            description: Free-text description.
            member_moniker: Originating member moniker (audit trail).
            conn: Optional caller-supplied DB connection. If provided, the
                  caller owns the transaction; the function does not commit
                  or close it. If None, a new connection is acquired via
                  ``database.connect`` and committed on success.
        """
        from bbsengine6 import database

        if amount <= 0:
            logentry(
                "amount must be positive",
                module="bank",
                action="add_funds_failed",
                moniker=moniker,
                amount=amount,
            )
            return {"success": False, "message": "Amount must be positive"}

        def _work(conn: Any) -> int:
            with database.cursor(conn) as cur:
                # Ensure account exists; race-safe via ON CONFLICT DO NOTHING.
                database.insert(
                    self.args,
                    "bank.__account",
                    {"moniker": moniker, "balance": 0},
                    primarykey="id",
                    returnid=False,
                    on_conflict="nothing",
                    conflict="moniker",
                    conn=conn,
                    commit=False,
                    raise_on_error=True,
                )
                # Atomic credit (no read-then-write TOCTOU).
                database.execute(cur, database.query(
                    "UPDATE bank.__account SET balance = balance + :amount "
                    "WHERE moniker = :moniker RETURNING balance",
                    amount=amount,
                    moniker=moniker,
                ))
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError("account vanished after upsert")
                new_balance = int(row["balance"])
                database.execute(cur, database.query(
                    "SELECT id FROM bank.__account WHERE moniker = :moniker",
                    moniker=moniker,
                ))
                acc = cur.fetchone()
                database.insert(
                    self.args,
                    "bank.__transaction",
                    {"accountid": acc["id"], "amount": amount, "transactiontype": transaction_type,
                     "description": description, "membermoniker": member_moniker, "shopmoniker": shopmoniker},
                    returnid=False,
                    conn=conn,
                    commit=False,
                    raise_on_error=True,
                )
                return new_balance

        if conn is not None:
            new_balance = _work(conn)
        else:
            with database.connect(self.args) as conn:
                new_balance = _work(conn)

        logentry(
            description or f"credit {transaction_type}",
            module="bank",
            action="add_funds",
            moniker=moniker,
            amount=amount,
            newbalance=new_balance,
        )

        return {
            "success": True,
            "message": f"Added {amount} to {moniker}",
            "new_balance": new_balance,
        }

    def issue(self, app: str, amount: int, reason: str, *, sysop: bool, member_moniker: str | None = None,
              **kwargs) -> Dict[str, Any]:
        """Print money into ``<app>_bank``: sysop-only, unlimited, reason required, existing accounts only.

        ``"_bank"`` is added here, so callers name the app (``"zoid6"``), not the account. An unknown app is refused and
        no account is created, so a typo cannot open a new bank. Every refusal happens before anything is written; a
        refused issue changes no balance and writes no transaction row. A success writes one ``issue`` row.
        """
        from bbsengine6 import database

        if sysop is not True:
            return {"success": False, "message": "only a sysop may issue money"}
        if not isinstance(app, str) or not app.strip():
            return {"success": False, "message": "an app name is required"}
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            return {"success": False, "message": "amount must be a positive whole number"}
        if not isinstance(reason, str) or not reason.strip():
            return {"success": False, "message": "a reason is required"}

        account = f"{app.strip()}_bank"

        def _work(cur: Any) -> Dict[str, Any]:
            database.execute(cur, database.query(
                "SELECT id, moniker, balance FROM bank.__account WHERE moniker = :moniker FOR UPDATE",
                moniker=account,
            ))
            row = cur.fetchone()
            if row is None:
                return {"success": False, "message": f"no bank account named {account}"}
            database.execute(cur, database.query(
                "UPDATE bank.__account SET balance = balance + :amount WHERE id = :id RETURNING balance",
                amount=amount,
                id=row["id"],
            ))
            new_balance = int(cur.fetchone()["balance"])
            database.insert(
                self.args,
                "bank.__transaction",
                {"accountid": row["id"], "amount": amount, "transactiontype": "issue",
                 "description": reason, "membermoniker": member_moniker or account},
                returnid=False,
                conn=conn,
                commit=False,
                raise_on_error=True,
            )
            return {"success": True, "message": f"Issued {amount} to {account}", "new_balance": new_balance}

        caller_owns = kwargs.get("conn") is not None
        with database.connect(self.args, **kwargs) as conn:
            with database.cursor(conn) as cur:
                outcome = _work(cur)
            if not caller_owns:
                if outcome.get("success"):
                    conn.commit()
                else:
                    conn.rollback()
        if outcome.get("success"):
            logentry(reason, module="bank", action="issue", moniker=account, amount=amount)
        return outcome

    def _account_exists(self, name: str, **kwargs) -> bool:
        from bbsengine6 import database

        with database.connect(self.args, **kwargs) as conn:
            with database.cursor(conn) as cur:
                database.execute(cur, database.query(
                    "SELECT 1 FROM bank.__account WHERE moniker = :moniker",
                    moniker=name,
                ))
                return cur.fetchone() is not None

    def install_app_account(self, app: str, amount: int, *, pool: str, **kwargs) -> Dict[str, Any]:
        """Fund ``<app>_bank`` from ``pool`` with ``amount``, once. Install code only.

        ``pool`` is required: each game names its own pool (empyre and casino pass zoid6_bank explicitly).

        If the app account already holds a balance, nothing is moved and the result is ``skipped``. This is what makes
        ``<app> --install`` safe to run again. The move itself is ``allocate``, so it is atomic and written as
        ``allocate_out`` / ``allocate_in``.
        """
        if not isinstance(app, str) or not app.strip():
            return {"success": False, "message": "an app name is required"}
        account = f"{app.strip()}_bank"
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            return {"success": False, "message": "amount must be a positive whole number"}

        # Funded once. The marker is the install's allocation row for this account, not the balance: an app spends from its
        # account (shop floats, the sawmill), so a low balance is not a shortfall, and refilling it would draw the pool again.
        reason = f"{app.strip()} install"
        if self._already_allocated(account, reason, **kwargs):
            return {"success": True, "skipped": True, "message": f"{account} already allocated"}
        result = self.allocate(pool, account, amount, reason, **kwargs)
        if not result.get("success"):
            return {"success": False, "message": result.get("message", "allocation failed")}
        return {"success": True, "message": f"Funded {account} with {amount} from {pool}"}

    def _already_allocated(self, account: str, reason: str, **kwargs) -> bool:
        """True when the install has already allocated to this account for this reason (the install's ledger row)."""
        from bbsengine6 import database

        with database.connect(self.args, **kwargs) as conn:
            with database.cursor(conn) as cur:
                database.execute(cur, database.query(
                    "select exists (select 1 from bank.__transaction t join bank.__account a on a.id = t.accountid "
                    "where a.moniker = :account and t.transactiontype = 'allocate_in' and t.description like :description)",
                    account=account,
                    description=f"allocate from %: {reason}",
                ))
                return bool(cur.fetchone()["exists"])

    def allocate(self, from_bank: str, to_bank: str, amount: int, reason: str, **kwargs) -> Dict[str, Any]:
        """Move ``amount`` from one bank account to another, atomically. For install code only.

        This is system-initiated, so it bypasses the transfer approval flow. It is not reachable from any console menu.
        Both account rows are locked ``FOR UPDATE`` in ascending id order. Every refusal is checked before anything is
        written, so a refused allocation changes no balance and writes no transaction row. Both sides are recorded as
        ``allocate_out`` and ``allocate_in``.
        """
        from bbsengine6 import database

        if not isinstance(from_bank, str) or not from_bank.strip() or not isinstance(to_bank, str) or not to_bank.strip():
            return {"success": False, "message": "both bank accounts must be named"}
        if from_bank == to_bank:
            return {"success": False, "message": "cannot allocate an account to itself"}
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            return {"success": False, "message": "amount must be a positive whole number"}
        if not isinstance(reason, str) or not reason.strip():
            return {"success": False, "message": "a reason is required"}

        def _work(cur: Any) -> Dict[str, Any]:
            database.execute(cur, database.query(
                "SELECT id, moniker, balance, currency FROM bank.__account "
                "WHERE moniker IN (:from_bank, :to_bank) ORDER BY id FOR UPDATE",
                from_bank=from_bank,
                to_bank=to_bank,
            ))
            rows = {r["moniker"]: r for r in cur.fetchall()}
            if from_bank not in rows:
                return {"success": False, "message": f"no bank account named {from_bank}"}
            if to_bank not in rows:
                return {"success": False, "message": f"no bank account named {to_bank}"}
            src, dst = rows[from_bank], rows[to_bank]
            if src["currency"] != dst["currency"]:
                return {
                    "success": False,
                    "message": f"cannot allocate across currencies ({src['currency']} to {dst['currency']}); use exchange",
                }
            if int(src["balance"]) < amount:
                return {"success": False, "message": "insufficient funds"}

            database.execute(cur, database.query(
                "UPDATE bank.__account SET balance = balance - :amount WHERE id = :id RETURNING balance",
                amount=amount,
                id=src["id"],
            ))
            from_new = int(cur.fetchone()["balance"])
            database.execute(cur, database.query(
                "UPDATE bank.__account SET balance = balance + :amount WHERE id = :id RETURNING balance",
                amount=amount,
                id=dst["id"],
            ))
            to_new = int(cur.fetchone()["balance"])
            for entry in (
                {"accountid": src["id"], "amount": amount, "transactiontype": "allocate_out",
                 "description": f"allocate to {to_bank}: {reason}", "membermoniker": from_bank},
                {"accountid": dst["id"], "amount": amount, "transactiontype": "allocate_in",
                 "description": f"allocate from {from_bank}: {reason}", "membermoniker": to_bank},
            ):
                database.insert(
                    self.args, "bank.__transaction", entry, returnid=False, conn=conn, commit=False,
                    raise_on_error=True,
                )
            return {"success": True, "message": f"Allocated {amount} from {from_bank} to {to_bank}",
                    "from_new_balance": from_new, "to_new_balance": to_new}

        # A caller's conn is used as given: allocate writes on it and leaves the commit to the caller. Without one,
        # allocate owns its session and commits or rolls back that session itself.
        caller_owns = kwargs.get("conn") is not None
        with database.connect(self.args, **kwargs) as conn:
            with database.cursor(conn) as cur:
                outcome = _work(cur)
            if not caller_owns:
                if outcome.get("success"):
                    conn.commit()
                else:
                    conn.rollback()
        if outcome.get("success"):
            logentry(
                reason,
                module="bank",
                action="allocate",
                moniker=from_bank,
                amount=amount,
                to=to_bank,
            )
        return outcome

    def exchange(
        self,
        moniker: str,
        amount: int,
        *,
        to: str,
        ratio: tuple,
        token_moniker: str,
        **kwargs,
    ) -> Dict[str, Any]:
        """Convert ``amount`` between credits and tokens at ``ratio`` = (num, den) tokens per den credits, in one transaction.

        ``to="tokens"``: credits are debited from ``moniker``, tokens credited to ``token_moniker``.
        ``to="credits"``: tokens are debited from ``moniker``, credits credited to ``token_moniker``.

        ``amount`` must be a positive integer. The conversion must be a whole number; otherwise the call is refused with no
        change. Both account rows are locked ``FOR UPDATE`` in ascending id order, so two opposing exchanges cannot deadlock.
        Each side writes a transaction row (``exchange_out`` / ``exchange_in``).
        """
        from bbsengine6 import database

        if to not in ("tokens", "credits"):
            return {"success": False, "message": "to must be 'tokens' or 'credits'"}
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            return {"success": False, "message": "Amount must be a positive whole number"}
        num, den = ratio
        if not (isinstance(num, int) and isinstance(den, int) and num > 0 and den > 0):
            return {"success": False, "message": "ratio must be two positive whole numbers"}

        if to == "tokens":
            scaled, out_side, in_side = amount * num, moniker, token_moniker
        else:
            scaled, out_side, in_side = amount * den, moniker, token_moniker
        if scaled % (den if to == "tokens" else num):
            return {
                "success": False,
                "message": f"{amount} does not convert to a whole number at ratio {num}:{den}",
            }
        received = scaled // (den if to == "tokens" else num)

        def _work(conn: Any) -> Dict[str, Any]:
            with database.cursor(conn) as cur:
                # Lock both existing accounts in ascending id order so opposing exchanges cannot deadlock. The screen
                # selects existing accounts; exchange must not invent one or silently apply a default currency.
                database.execute(cur, database.query(
                    "SELECT id, moniker, balance, currency FROM bank.__account "
                    "WHERE moniker IN (:out_side, :in_side) ORDER BY id FOR UPDATE",
                    out_side=out_side,
                    in_side=in_side,
                ))
                rows = {r["moniker"]: r for r in cur.fetchall()}
                if out_side not in rows or in_side not in rows:
                    return {"success": False, "message": "exchange account not found"}
                out_row, in_row = rows[out_side], rows[in_side]
                expected_out, expected_in = (("credits", "tokens") if to == "tokens" else ("tokens", "credits"))
                if out_row["currency"] != expected_out or in_row["currency"] != expected_in:
                    return {"success": False, "message": f"exchange requires {expected_out} to {expected_in} accounts"}
                if out_row["balance"] < amount:
                    return {"success": False, "message": "Insufficient funds"}

                database.execute(cur, database.query(
                    "UPDATE bank.__account SET balance = balance - :amount WHERE id = :id RETURNING balance",
                    amount=amount,
                    id=out_row["id"],
                ))
                out_new = int(cur.fetchone()["balance"])
                database.execute(cur, database.query(
                    "UPDATE bank.__account SET balance = balance + :amount WHERE id = :id RETURNING balance",
                    amount=received,
                    id=in_row["id"],
                ))
                in_new = int(cur.fetchone()["balance"])
                for entry in (
                    {"accountid": out_row["id"], "amount": amount, "transactiontype": "exchange_out",
                     "description": f"exchange to {to}", "membermoniker": moniker},
                    {"accountid": in_row["id"], "amount": received, "transactiontype": "exchange_in",
                     "description": f"exchange from {moniker}", "membermoniker": moniker},
                ):
                    database.insert(
                        self.args, "bank.__transaction", entry, returnid=False, conn=conn, commit=False,
                        raise_on_error=True,
                    )
                return {"success": True, "out_new": out_new, "in_new": in_new}

        with database.connect(self.args, **kwargs) as conn:
            outcome = _work(conn)
        if not outcome.get("success"):
            return outcome

        result: Dict[str, Any] = {
            "success": True,
            "message": f"Exchanged {amount} {'credits' if to == 'tokens' else 'tokens'} for {received} "
                       f"{'tokens' if to == 'tokens' else 'credits'}",
            "new_balance": outcome["out_new"],
        }
        result["tokens" if to == "tokens" else "credits"] = received
        return result

    def remove_funds(
        self,
        moniker: str,
        amount: int,
        transaction_type: str = "debit",
        description: str = "",
        member_moniker: str = "",
        conn: Any = None,
        shopmoniker: str | None = None,
    ) -> Dict[str, Any]:
        """Remove funds from an account.

        Args:
            moniker: Account owner moniker.
            amount: Positive integer amount to debit.
            transaction_type: Transaction type label.
            description: Free-text description.
            member_moniker: Originating member moniker (audit trail).
            conn: Optional caller-supplied DB connection. If provided, the
                  caller owns the transaction; the function does not commit
                  or close it. If None, a new connection is acquired via
                  ``database.connect`` and committed on success.
        """
        from bbsengine6 import database

        if amount <= 0:
            logentry(
                "amount must be positive",
                module="bank",
                action="remove_funds_failed",
                moniker=moniker,
                amount=amount,
            )
            return {"success": False, "message": "Amount must be positive"}

        def _work(conn: Any) -> tuple[bool, int | None, str | None]:
            with database.cursor(conn) as cur:
                # Atomic debit guarded by sufficient balance.
                database.execute(cur, database.query(
                    "UPDATE bank.__account SET balance = balance - :amount "
                    "WHERE moniker = :moniker AND balance >= :amount RETURNING id, balance",
                    amount=amount,
                    moniker=moniker,
                ))
                row = cur.fetchone()
                if row is None:
                    # Either no account, or balance < amount.
                    database.execute(cur, database.query(
                        "SELECT balance FROM bank.__account WHERE moniker = :moniker",
                        moniker=moniker,
                    ))
                    acc = cur.fetchone()
                    if acc is None:
                        return (False, None, "Account not found")
                    return (False, int(acc["balance"]), "Insufficient funds")
                account_id = row["id"]
                new_balance = int(row["balance"])
                database.insert(
                    self.args,
                    "bank.__transaction",
                    {"accountid": account_id, "amount": amount, "transactiontype": transaction_type,
                     "description": description, "membermoniker": member_moniker, "shopmoniker": shopmoniker},
                    returnid=False,
                    conn=conn,
                    commit=False,
                    raise_on_error=True,
                )
                return (True, new_balance, None)

        if conn is not None:
            ok, new_balance, msg = _work(conn)
        else:
            with database.connect(self.args) as conn:
                ok, new_balance, msg = _work(conn)

        if not ok:
            logentry(
                msg or "remove_funds failed",
                module="bank",
                action="remove_funds_failed",
                moniker=moniker,
                amount=amount,
                balance=new_balance,
            )
            if new_balance is None:
                return {"success": False, "message": msg}
            return {"success": False, "message": f"Insufficient funds. Balance: {new_balance}"}

        logentry(
            description or f"debit {transaction_type}",
            module="bank",
            action="remove_funds",
            moniker=moniker,
            amount=amount,
            newbalance=new_balance,
        )

        return {
            "success": True,
            "message": f"Removed {amount} from {moniker}",
            "new_balance": new_balance,
        }

    def transfer(
        self,
        from_moniker: str,
        to_moniker: str,
        amount: int,
        requested_by: str,
        **kwargs,
    ) -> Dict[str, Any]:
        """Create a transfer request."""
        result = self.transfer_obj.create(from_moniker, to_moniker, amount, requested_by, **kwargs)

        if result.get("success"):
            logentry(
                f"requested by {requested_by}",
                module="bank",
                action="transfer_request",
                moniker=from_moniker,
                amount=amount,
                to=to_moniker,
                transferid=result.get("transfer_id"),
            )
        else:
            logentry(
                result.get("message", "transfer failed"),
                module="bank",
                action="transfer_failed",
                moniker=from_moniker,
                amount=amount,
                to=to_moniker,
                level=logging.WARNING,
            )

        return result

    def approve_transfer(self, transfer_id: int, responded_by: str, **kwargs) -> Dict[str, Any]:
        """Approve a transfer."""
        result = self.transfer_obj.approve(transfer_id, responded_by, **kwargs)

        if result.get("success"):
            logentry(
                "approved transfer",
                module="bank",
                action="transfer_approve",
                moniker=responded_by,
                transferid=transfer_id,
                amount=result.get("amount", 0),
                frombalance=result.get("from_balance"),
                tobalance=result.get("to_balance"),
            )
        else:
            logentry(
                result.get("message", "approval failed"),
                module="bank",
                action="transfer_approve_failed",
                moniker=responded_by,
                transferid=transfer_id,
                level=logging.WARNING,
            )

        return result

    def reject_transfer(self, transfer_id: int, responded_by: str, **kwargs) -> Dict[str, Any]:
        """Reject a transfer."""
        result = self.transfer_obj.reject(transfer_id, responded_by, **kwargs)

        if result.get("success"):
            logentry(
                "rejected transfer",
                module="bank",
                action="transfer_reject",
                moniker=responded_by,
                transferid=transfer_id,
            )
        else:
            logentry(
                result.get("message", "rejection failed"),
                module="bank",
                action="transfer_reject_failed",
                moniker=responded_by,
                transferid=transfer_id,
                level=logging.WARNING,
            )

        return result

    def get_history(self, moniker: str, limit: int = 50, **kwargs) -> List[Dict[str, Any]]:
        """Get transaction history; a passed conn is reused by the read."""
        return self.transaction.get_history(moniker, limit, **kwargs)

    def get_pending_transfers(self, moniker: str = "", is_sysop: bool = False, **kwargs) -> List[Dict[str, Any]]:
        """Get pending transfers; a passed conn is reused by the read."""
        return self.transfer_obj.get_pending(moniker, is_sysop, **kwargs)

    def list_all(self) -> List[Dict[str, Any]]:
        """List all accounts with balances."""
        from bbsengine6 import database

        with database.connect(self.args) as conn:
            with database.cursor(conn) as cur:
                database.execute(cur, database.query("SELECT moniker, balance FROM bank.__account ORDER BY moniker"))
                return [{"moniker": row["moniker"], "balance": int(row["balance"])} for row in cur]
