from typing import Any, Dict, List, Optional

from bbsengine6 import database


class Transaction:
    """Account transaction ledger."""

    def __init__(self, args: Any):
        self.args = args

    def add(
        self,
        account_moniker: str,
        amount: int,
        transaction_type: str,
        description: str = "",
        related_moniker: str = "",
        member_moniker: str = "",
        **kwargs,
    ) -> Optional[Dict[str, Any]]:
        """Add a transaction record."""
        with database.connect(self.args, **kwargs) as conn:
            with database.cursor(conn) as cur:
                database.execute(cur, database.query(
                    "SELECT id FROM bank.__account WHERE moniker = :moniker",
                    moniker=account_moniker,
                ))
                row = cur.fetchone()
                if not row:
                    return None
                account_id = row["id"]

            transaction_id = database.insert(
                self.args,
                "bank.__transaction",
                {
                    "accountid": account_id,
                    "amount": amount,
                    "transactiontype": transaction_type,
                    "description": description,
                    "relatedmoniker": related_moniker,
                    "membermoniker": member_moniker,
                },
                returnid=True,
                conn=conn,
                commit=False,
                raise_on_error=True,
            )
            with database.cursor(conn) as cur:
                database.execute(cur, database.query(
                    "SELECT * FROM bank.__transaction WHERE id = :id",
                    id=transaction_id,
                ))
                row = cur.fetchone()
                return self._row_to_dict(row)

    def get_history(self, moniker: str, limit: int = 50, **kwargs) -> List[Dict[str, Any]]:
        """Get transaction history for an account."""
        with database.connect(self.args, **kwargs) as conn, database.cursor(conn) as cur:
            database.execute(cur, database.query(
                "SELECT t.* FROM bank.__transaction t "
                "JOIN bank.__account a ON a.id = t.accountid "
                "WHERE a.moniker = :moniker ORDER BY t.dateposted DESC LIMIT :limit",
                moniker=moniker,
                limit=int(limit),
            ))
            return [self._row_to_dict(row) for row in cur]

    def _row_to_dict(self, row: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "accountid": row["accountid"],
            "amount": int(row["amount"]),
            "transactiontype": row["transactiontype"],
            "description": row["description"],
            "relatedmoniker": row["relatedmoniker"],
            "membermoniker": row["membermoniker"],
            "dateposted": row["dateposted"],
        }
