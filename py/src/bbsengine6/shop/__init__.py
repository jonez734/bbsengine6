"""The shop behaviour shared by every shop: its record, owner and ledger, by moniker. Names no shop.

Stock, restock and the office stay in the game that owns the items (empyre) until the item tables are decided.
"""

from . import ledger, owner, record

__all__ = ["ledger", "owner", "record"]
