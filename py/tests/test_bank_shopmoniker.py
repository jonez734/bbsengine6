"""add_funds / remove_funds record the shop that produced the row (bank.__transaction.shopmoniker) and take the caller's
connection, so a shop sale's coins and stock commit together.

Runs against zoid6test with scratch rows, removed afterwards. Written before the keyword exists, so it fails first.
"""

import argparse
import getpass

import pytest

from bbsengine6 import bank, database

ACCOUNT = "zz_shopmoniker_acct"
SHOP = "zz_shopmoniker_shop"


def make_test_args(databasename: str = "zoid6test"):
    parser = argparse.ArgumentParser()
    parser.add_argument("--debug", action="store_true", default=False)
    database.buildargdatabasegroup(parser, {
        "databasename": databasename, "databasehost": "/var/run/postgresql", "databaseport": 5432,
        "databaseuser": getpass.getuser(), "databasepassword": None,
    })
    return parser.parse_args([])


@pytest.fixture
def args():
    return make_test_args()


@pytest.fixture
def scratch(args):
    with database.connect(args) as c:
        with database.cursor(c) as cur:
            cur.execute("insert into bank.__account (moniker, balance, currency) values (%s, 0, 'coins') "
                        "on conflict (moniker) do nothing", (ACCOUNT,))
            cur.execute("insert into shop.__shop (moniker, bankaccount, status) values (%s, %s, 'open') "
                        "on conflict (moniker) do nothing", (SHOP, ACCOUNT))
        c.commit()
    yield args
    with database.connect(args) as c:
        with database.cursor(c) as cur:
            cur.execute("delete from bank.__transaction where accountid in "
                        "(select id from bank.__account where moniker = %s)", (ACCOUNT,))
            cur.execute("delete from shop.__shop where moniker = %s", (SHOP,))
            cur.execute("delete from bank.__account where moniker = %s", (ACCOUNT,))
        c.commit()


def _last_row(conn):
    with database.cursor(conn) as cur:
        cur.execute("select t.transactiontype, t.shopmoniker from bank.__transaction t "
                    "join bank.__account a on a.id = t.accountid where a.moniker = %s order by t.id desc limit 1",
                    (ACCOUNT,))
        return cur.fetchone()


def test_add_funds_writes_the_shopmoniker_on_the_ledger_row(scratch):
    svc = bank.BankService(scratch)
    with database.connect(scratch) as c:
        result = svc.add_funds(ACCOUNT, 5, transaction_type="shop_sale", description="sold",
                               shopmoniker=SHOP, conn=c)
        assert result["success"] is True
        c.commit()
    with database.connect(scratch) as c:
        row = _last_row(c)
    assert row["shopmoniker"] == SHOP


def test_remove_funds_writes_the_shopmoniker_on_the_ledger_row(scratch):
    svc = bank.BankService(scratch)
    with database.connect(scratch) as c:
        svc.add_funds(ACCOUNT, 9, transaction_type="deposit", description="seed", conn=c)
        c.commit()
    with database.connect(scratch) as c:
        result = svc.remove_funds(ACCOUNT, 4, transaction_type="shop_purchase", description="bought",
                                  shopmoniker=SHOP, conn=c)
        assert result["success"] is True
        c.commit()
    with database.connect(scratch) as c:
        row = _last_row(c)
    assert row["shopmoniker"] == SHOP


def test_a_caller_connection_is_used_so_a_rollback_undoes_the_credit(scratch):
    svc = bank.BankService(scratch)
    with database.connect(scratch) as c:
        svc.add_funds(ACCOUNT, 7, transaction_type="shop_sale", shopmoniker=SHOP, conn=c)
        c.rollback()
    assert svc.get_balance(ACCOUNT) == 0


def test_a_shop_type_without_a_shopmoniker_is_refused_by_the_ledger(scratch):
    svc = bank.BankService(scratch)
    with pytest.raises(Exception):
        with database.connect(scratch) as c:
            svc.add_funds(ACCOUNT, 3, transaction_type="shop_sale", description="no shop", conn=c)
            c.commit()


def test_a_non_shop_row_keeps_a_null_shopmoniker(scratch):
    svc = bank.BankService(scratch)
    with database.connect(scratch) as c:
        svc.add_funds(ACCOUNT, 2, transaction_type="trade", description="barter", conn=c)
        c.commit()
    with database.connect(scratch) as c:
        row = _last_row(c)
    assert row["shopmoniker"] is None
