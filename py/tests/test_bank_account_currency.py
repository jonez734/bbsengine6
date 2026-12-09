"""bank.__account.currency: every account has a currency, defaulting to 'credits'.

Runs against zoid6test with scratch accounts, removed afterwards. Created before the column exists, so the first run
fails for the right reason.
"""

import argparse
import getpass

import pytest

from bbsengine6 import database
from bbsengine6.bank import bank as bankmod

PROBE = "zz_currency_probe"


def make_test_args(databasename: str = "zoid6test"):
    parser = argparse.ArgumentParser()
    parser.add_argument("--debug", action="store_true", default=False)
    defaults = {
        "databasename": databasename,
        "databasehost": "/var/run/postgresql",
        "databaseport": 5432,
        "databaseuser": getpass.getuser(),
        "databasepassword": None,
    }
    database.buildargdatabasegroup(parser, defaults)
    return parser.parse_args([])


@pytest.fixture
def test_args():
    return make_test_args()


@pytest.fixture
def test_pool(test_args):
    with database.isolated_pool_cache():
        yield database.getpool(test_args, dbname=test_args.databasename)


@pytest.fixture
def conn(test_args, test_pool):
    with database.connect(test_args, pool=test_pool) as c:
        yield c


def _currency_column(conn):
    with database.cursor(conn) as cur:
        cur.execute("select column_name, column_default, is_nullable from information_schema.columns "
                    "where table_schema='bank' and table_name='__account' and column_name='currency'")
        return cur.fetchone()


def test_the_currency_column_exists_and_is_not_null_with_a_credits_default(conn):
    row = _currency_column(conn)
    assert row is not None, "bank.__account.currency must exist"
    assert row["is_nullable"] == "NO"
    assert "credits" in (row["column_default"] or "")


def test_a_new_account_is_credits_by_default(test_args, test_pool, conn):
    svc = bankmod.BankService(test_args)
    svc.account.get_or_create(PROBE, 0)
    try:
        with database.cursor(conn) as cur:
            cur.execute("select currency from bank.__account where moniker = %s", (PROBE,))
            assert cur.fetchone()["currency"] == "credits"
    finally:
        with database.cursor(conn) as cur:
            cur.execute("delete from bank.__account where moniker = %s", (PROBE,))
        conn.commit()
