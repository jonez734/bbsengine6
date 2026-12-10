"""A restock charges the shop's own bank account at the item's buy-back price (buyprice), in one transaction with the stock.

The shop's account is shop.__shop.bankaccount. Refused with nothing changed when the account cannot pay, or the item has no
buy price. Runs against zoid6test with scratch rows, removed afterwards.
"""

import argparse
import getpass

import pytest

from bbsengine6 import bank, database
from bbsengine6.shop import restock


def make_test_args(databasename: str = "zoid6test"):
    parser = argparse.ArgumentParser()
    parser.add_argument("--debug", action="store_true", default=False)
    database.buildargdatabasegroup(parser, {
        "databasename": databasename, "databasehost": "/var/run/postgresql", "databaseport": 5432,
        "databaseuser": getpass.getuser(), "databasepassword": None,
    })
    return parser.parse_args([])


@pytest.fixture
def test_args():
    return make_test_args()


@pytest.fixture
def test_pool():
    return None

SHOP = "zz_rc_shop"
ACCOUNT = "zz_rc_acct"
ITEM = "zz_rc_item"


@pytest.fixture
def shop(test_args, test_pool):
    bank.BankService(test_args).account.get_or_create(ACCOUNT, 0)
    with database.connect(test_args, pool=test_pool) as c:
        with database.cursor(c) as cur:
            cur.execute("insert into shop.__shop (moniker, bankaccount, status) values (%s, %s, 'open') "
                        "on conflict (moniker) do update set bankaccount = excluded.bankaccount", (SHOP, ACCOUNT))
            cur.execute("insert into shop.__shop_item (moniker, status, price, buyprice) values (%s, 'open', 10, 4) "
                        "on conflict (moniker) do update set price = 10, buyprice = 4", (ITEM,))
            cur.execute("insert into shop.__shop_storage (shopmoniker, itemmoniker, count) values (%s, %s, 3) "
                        "on conflict (shopmoniker, itemmoniker) do update set count = 3", (SHOP, ITEM))
            cur.execute("update bank.__account set balance = 100 where moniker = %s", (ACCOUNT,))
        c.commit()
    yield
    with database.connect(test_args, pool=test_pool) as c:
        with database.cursor(c) as cur:
            cur.execute("delete from shop.__shop_storage where shopmoniker = %s", (SHOP,))
            cur.execute("delete from bank.__transaction where shopmoniker = %s", (SHOP,))
            cur.execute("delete from shop.__shop where moniker = %s", (SHOP,))
            cur.execute("delete from shop.__shop_item where moniker = %s", (ITEM,))
            cur.execute("delete from bank.__account where moniker = %s", (ACCOUNT,))
        c.commit()


def _state(test_args, test_pool):
    with database.connect(test_args, pool=test_pool) as c:
        with database.cursor(c) as cur:
            cur.execute("select balance from bank.__account where moniker = %s", (ACCOUNT,))
            bal = int(cur.fetchone()["balance"])
            cur.execute("select count from shop.__shop_storage where shopmoniker=%s and itemmoniker=%s", (SHOP, ITEM))
            cnt = int(cur.fetchone()["count"])
    return bal, cnt


def test_a_restock_charges_the_shop_account_at_buyprice(shop, test_args, test_pool):
    with database.connect(test_args, pool=test_pool) as c:
        result = restock.add(c, SHOP, ITEM, 5, sysop=True)
        c.commit()
    assert result["success"] is True
    bal, cnt = _state(test_args, test_pool)
    assert cnt == 8
    assert bal == 100 - 5 * 4


def test_the_charge_is_the_buyprice_not_the_sale_price(shop, test_args, test_pool):
    with database.connect(test_args, pool=test_pool) as c:
        restock.add(c, SHOP, ITEM, 2, sysop=True)
        c.commit()
    bal, _ = _state(test_args, test_pool)
    assert bal == 100 - 2 * 4
    assert bal != 100 - 2 * 10


def test_the_charge_is_recorded_on_the_shop_ledger(shop, test_args, test_pool):
    with database.connect(test_args, pool=test_pool) as c:
        restock.add(c, SHOP, ITEM, 5, sysop=True)
        c.commit()
    with database.connect(test_args, pool=test_pool) as c:
        with database.cursor(c) as cur:
            cur.execute("select transactiontype, shopmoniker, amount from bank.__transaction where shopmoniker = %s", (SHOP,))
            rows = cur.fetchall()
    assert len(rows) == 1
    assert rows[0]["transactiontype"] == "shop_sale"
    assert rows[0]["amount"] == 20


def test_a_shop_account_too_short_is_refused_and_nothing_changes(shop, test_args, test_pool):
    with database.connect(test_args, pool=test_pool) as c:
        with database.cursor(c) as cur:
            cur.execute("update bank.__account set balance = 5 where moniker = %s", (ACCOUNT,))
        c.commit()
    with database.connect(test_args, pool=test_pool) as c:
        result = restock.add(c, SHOP, ITEM, 5, sysop=True)
        c.rollback()
    assert result["success"] is False
    assert _state(test_args, test_pool) == (5, 3)


def test_an_item_with_no_buyprice_is_refused_and_nothing_changes(shop, test_args, test_pool):
    with database.connect(test_args, pool=test_pool) as c:
        with database.cursor(c) as cur:
            cur.execute("update shop.__shop_item set buyprice = null where moniker = %s", (ITEM,))
        c.commit()
    with database.connect(test_args, pool=test_pool) as c:
        result = restock.add(c, SHOP, ITEM, 5, sysop=True)
        c.rollback()
    assert result["success"] is False
    assert _state(test_args, test_pool) == (100, 3)


# A shop without an account cannot exist: shop.__shop.bankaccount is NOT NULL and a foreign key (checked on zoid6test).
