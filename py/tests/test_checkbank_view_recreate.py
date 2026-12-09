"""checkbank owns the bank views and shop.shop, in dependency order.

Each view depends on a table checkbank creates first. The drop guard in test_drop_views_for_recreate.py reads the same
BANK_CLASSES list, so the drop file and the recreate list cannot drift.
"""

import pytest

from bbsengine6.backend import checkbank


def _names():
    return [cls for cls, _ in checkbank.BANK_CLASSES]


@pytest.mark.unit
def test_the_shop_view_is_loaded_from_its_file():
    assert dict(checkbank.BANK_CLASSES)["shop.shop"] == "shop_shop_view.sql"


@pytest.mark.unit
def test_each_bank_view_comes_after_its_table():
    names = _names()
    assert names.index("bank.__account") < names.index("bank.account")
    assert names.index("bank.__transaction") < names.index("bank.transaction")


@pytest.mark.unit
def test_the_shop_view_comes_after_the_bank_transaction_view():
    # shop.shop reads shop.__shop, and the ledger's shopmoniker must exist before bank.transaction is built.
    names = _names()
    assert names.index("bank.transaction") < names.index("shop.shop")
