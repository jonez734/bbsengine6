"""The shop behaviour shared by every shop, by moniker, naming no shop: the record, owner and ledger, and the item stock,
restock and office. The tables are the shop schema (shop.__shop, shop.__shop_item, shop.__shop_storage).

A game keeps its own town row and its items' rules (empyre keeps the Iron Works menu and seeding). It passes its own
player table to the office's owner completer; the default is engine.__member.
"""

from . import ledger, office, owner, record, restock, stock

__all__ = ["ledger", "office", "owner", "record", "restock", "stock"]
