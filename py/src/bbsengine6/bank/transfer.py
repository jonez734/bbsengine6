from datetime import datetime, timezone
from typing import Any, Dict, List

from bbsengine6 import database


class Transfer:
    """Pending transfers between accounts."""

    def __init__(self, args: Any):
        self.args = args

    def create(
        self,
        from_moniker: str,
        to_moniker: str,
        amount: int,
        requested_by: str,
        **kwargs,
    ) -> Dict[str, Any]:
        """Create a pending transfer request."""
        if from_moniker == to_moniker:
            return {"success": False, "message": "Cannot transfer to same account"}

        if amount <= 0:
            return {"success": False, "message": "Amount must be positive"}

        with database.connect(self.args, **kwargs) as conn:
            with database.cursor(conn) as cur:
                database.execute(cur, database.query(
                    "SELECT id, balance, maxtransfer, currency FROM bank.__account WHERE moniker = :moniker",
                    moniker=from_moniker,
                ))
                from_row = cur.fetchone()
                if not from_row:
                    return {"success": False, "message": "Source account not found"}

                if from_row["balance"] < amount:
                    return {"success": False, "message": f"Insufficient funds. Balance: {from_row['balance']}"}

                if amount > from_row["maxtransfer"]:
                    return {"success": False, "message": f"Amount exceeds max transfer limit: {from_row['maxtransfer']}"}

                database.execute(cur, database.query(
                    "SELECT id, currency FROM bank.__account WHERE moniker = :moniker",
                    moniker=to_moniker,
                ))
                to_row = cur.fetchone()
                if not to_row:
                    return {"success": False, "message": "Destination account not found"}
                if from_row["currency"] != to_row["currency"]:
                    return {"success": False, "message": "cannot transfer across currencies; use exchange"}

                transfer_id = database.insert(
                    self.args,
                    "bank.__transfer",
                    {"fromaccountid": from_row["id"], "toaccountid": to_row["id"],
                     "amount": amount, "requestedby": requested_by, "status": "pending"},
                    returnid=True,
                    conn=conn,
                    commit=False,
                    raise_on_error=True,
                )
                return {
                    "success": True,
                    "message": f"Transfer request created. ID: {transfer_id}",
                    "transfer_id": transfer_id,
                }

    def approve(self, transfer_id: int, responded_by: str, **kwargs) -> Dict[str, Any]:
        """Approve a pending transfer.

        Performed in a single transaction with SELECT ... FOR UPDATE on both
        account rows so concurrent approvals cannot double-spend. Responders
        may not approve their own transfer request.
        """
        with database.connect(self.args, **kwargs) as conn:
            with database.cursor(conn) as cur:
                database.execute(cur, database.query(
                    "SELECT * FROM bank.__transfer WHERE id = :id AND status = 'pending' FOR UPDATE",
                    id=transfer_id,
                ))
                row = cur.fetchone()
                if not row:
                    return {"success": False, "message": "Transfer not found or already processed"}

                if row.get("requestedby") and responded_by and row["requestedby"] == responded_by:
                    return {"success": False, "message": "Cannot approve your own transfer"}

                # Lock both account rows in a deterministic order to avoid
                # cross-transaction deadlocks.
                from_id = int(row["fromaccountid"])
                to_id = int(row["toaccountid"])
                first, second = (from_id, to_id) if from_id < to_id else (to_id, from_id)
                database.execute(cur, database.query(
                    "SELECT id, moniker, balance, currency FROM bank.__account "
                    "WHERE id IN (:first, :second) ORDER BY id FOR UPDATE",
                    first=first,
                    second=second,
                ))
                accounts = {r["id"]: r for r in cur.fetchall()}
                from_acc = accounts[from_id]
                to_acc = accounts[to_id]
                amount = int(row["amount"])
                if from_acc["currency"] != to_acc["currency"]:
                    return {"success": False, "message": "cannot approve a transfer across currencies; use exchange"}

                if int(from_acc["balance"]) < amount:
                    database.update(
                        self.args, "bank.__transfer", transfer_id,
                        {"status": "rejected", "respondedby": responded_by,
                         "respondedat": datetime.now(timezone.utc)},
                        primarykey="id", conn=conn, commit=False, raise_on_error=True,
                    )
                    return {"success": False, "message": "Insufficient funds"}

                # Atomic balance moves within the locked transaction.
                database.execute(cur, database.query(
                    "UPDATE bank.__account SET balance = balance - :amount "
                    "WHERE id = :id AND balance >= :amount RETURNING balance",
                    amount=amount,
                    id=from_id,
                ))
                row_from = cur.fetchone()
                if row_from is None:
                    # Lost the race after taking the lock; should be rare.
                    database.update(
                        self.args, "bank.__transfer", transfer_id,
                        {"status": "rejected", "respondedby": responded_by,
                         "respondedat": datetime.now(timezone.utc)},
                        primarykey="id", conn=conn, commit=False, raise_on_error=True,
                    )
                    return {"success": False, "message": "Insufficient funds at commit"}
                database.execute(cur, database.query(
                    "UPDATE bank.__account SET balance = balance + :amount WHERE id = :id RETURNING balance",
                    amount=amount,
                    id=to_id,
                ))
                row_to = cur.fetchone()

                database.insert(
                    self.args, "bank.__transaction",
                    {"accountid": from_id, "amount": amount, "transactiontype": "debit",
                     "description": "Transfer out", "relatedmoniker": to_acc["moniker"],
                     "membermoniker": responded_by},
                    returnid=False, conn=conn, commit=False, raise_on_error=True,
                )
                database.insert(
                    self.args, "bank.__transaction",
                    {"accountid": to_id, "amount": amount, "transactiontype": "credit",
                     "description": "Transfer in", "relatedmoniker": from_acc["moniker"],
                     "membermoniker": responded_by},
                    returnid=False, conn=conn, commit=False, raise_on_error=True,
                )

                database.update(
                    self.args, "bank.__transfer", transfer_id,
                    {"status": "approved", "respondedby": responded_by,
                     "respondedat": datetime.now(timezone.utc)},
                    primarykey="id", conn=conn, commit=False, raise_on_error=True,
                )

                return {
                    "success": True,
                    "message": f"Transfer of {amount} approved",
                    "from_balance": int(row_from["balance"]),
                    "to_balance": int(row_to["balance"]),
                }

    def reject(self, transfer_id: int, responded_by: str, **kwargs) -> Dict[str, Any]:
        """Reject a pending transfer."""
        with database.connect(self.args, **kwargs) as conn:
            with database.cursor(conn) as cur:
                database.execute(cur, database.query(
                    "SELECT * FROM bank.__transfer WHERE id = :id AND status = 'pending' FOR UPDATE",
                    id=transfer_id,
                ))
                row = cur.fetchone()
                if not row:
                    return {"success": False, "message": "Transfer not found or already processed"}

                database.update(
                    self.args, "bank.__transfer", transfer_id,
                    {"status": "rejected", "respondedby": responded_by,
                     "respondedat": datetime.now(timezone.utc)},
                    primarykey="id", conn=conn, commit=False, raise_on_error=True,
                )

                return {"success": True, "message": f"Transfer {transfer_id} rejected"}

    def get_pending(self, moniker: str = "", is_sysop: bool = False, **kwargs) -> List[Dict[str, Any]]:
        """Get pending transfers."""
        with database.connect(self.args, **kwargs) as conn:
            with database.cursor(conn) as cur:
                if is_sysop:
                    database.execute(cur, database.query(
                        "SELECT t.*, a1.moniker as from_moniker, a2.moniker as to_moniker "
                        "FROM bank.__transfer t JOIN bank.__account a1 ON a1.id = t.fromaccountid "
                        "JOIN bank.__account a2 ON a2.id = t.toaccountid "
                        "WHERE t.status = 'pending' ORDER BY t.requestedat DESC"
                    ))
                elif moniker:
                    database.execute(cur, database.query(
                        "SELECT t.*, a1.moniker as from_moniker, a2.moniker as to_moniker "
                        "FROM bank.__transfer t JOIN bank.__account a1 ON a1.id = t.fromaccountid "
                        "JOIN bank.__account a2 ON a2.id = t.toaccountid "
                        "WHERE (a1.moniker = :moniker OR a2.moniker = :moniker) "
                        "AND t.status = 'pending' ORDER BY t.requestedat DESC",
                        moniker=moniker,
                    ))
                else:
                    return []

                return [self._row_to_dict(row) for row in cur]

    def _row_to_dict(self, row: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "fromaccountid": row["fromaccountid"],
            "toaccountid": row["toaccountid"],
            "from_moniker": row.get("from_moniker", ""),
            "to_moniker": row.get("to_moniker", ""),
            "amount": int(row["amount"]),
            "status": row["status"],
            "requestedby": row["requestedby"],
            "requestedat": row["requestedat"],
            "respondedby": row["respondedby"],
            "respondedat": row["respondedat"],
        }
