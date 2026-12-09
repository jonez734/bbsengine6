"""The shop record (shop.__shop) and the ledger's shopmoniker column.

shop.__shop belongs to bbsengine6: moniker, bank account (FK to bank.__account), owner (FK to engine.__member), status,
modulepath. bank.__transaction.shopmoniker is nullable, references shop.__shop, and a shop transaction type must carry
one. Runs against zoid6test with scratch rows, removed afterwards.
"""

import argparse
import getpass

import pytest

from bbsengine6 import bank, database

SHOP = "zz_ledger_shop"
SHOP_ACCOUNT = "zz_ledger_shop_bank"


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
def test_pool(test_args):
    with database.isolated_pool_cache():
        yield database.getpool(test_args, dbname=test_args.databasename)


@pytest.fixture
def conn(test_args, test_pool):
    with database.connect(test_args, pool=test_pool) as c:
        yield c


def _columns(conn, table, schema="shop"):
    with database.cursor(conn) as cur:
        cur.execute("select column_name, is_nullable from information_schema.columns "
                    "where table_schema=%s and table_name=%s", (schema, table))
        return {r["column_name"]: r["is_nullable"] for r in cur.fetchall()}


def test_the_shop_table_has_moniker_bank_account_owner_status_and_modulepath(conn):
    cols = _columns(conn, "__shop")
    for name in ("moniker", "bankaccount", "ownermoniker", "status", "modulepath", "dateupdated"):
        assert name in cols, f"shop.__shop.{name} is missing"


def test_the_shop_bank_account_references_the_bank_account(conn):
    with database.cursor(conn) as cur:
        cur.execute("select pg_get_constraintdef(oid) from pg_constraint "
                    "where conrelid = 'shop.__shop'::regclass and contype = 'f' "
                    "and pg_get_constraintdef(oid) like '%bank.__account%'")
        assert cur.fetchone() is not None


def test_the_shop_owner_references_engine_member(conn):
    with database.cursor(conn) as cur:
        cur.execute("select pg_get_constraintdef(oid) from pg_constraint "
                    "where conrelid = 'shop.__shop'::regclass and contype = 'f' "
                    "and pg_get_constraintdef(oid) like '%engine.__member%'")
        assert cur.fetchone() is not None


def test_the_ledger_shopmoniker_is_nullable_and_references_the_shop(conn):
    cols = _columns(conn, "__transaction", schema="bank")
    assert cols.get("shopmoniker") == "YES"
    with database.cursor(conn) as cur:
        cur.execute("select pg_get_constraintdef(oid) from pg_constraint "
                    "where conrelid = 'bank.__transaction'::regclass and contype = 'f' "
                    "and pg_get_constraintdef(oid) like '%shop.__shop%'")
        assert cur.fetchone() is not None


def test_a_shop_transaction_without_a_shop_is_refused(test_args, test_pool, conn):
    svc = bank.BankService(test_args)
    svc.account.get_or_create(SHOP_ACCOUNT, 0)
    with database.cursor(conn) as cur:
        cur.execute("select id from bank.__account where moniker = %s", (SHOP_ACCOUNT,))
        account_id = cur.fetchone()["id"]
    try:
        with pytest.raises(Exception):
            with database.cursor(conn) as cur:
                cur.execute("insert into bank.__transaction (accountid, amount, transactiontype) "
                            "values (%s, 1, 'shop_sale')", (account_id,))
    finally:
        conn.rollback()
        with database.cursor(conn) as cur:
            cur.execute("delete from bank.__account where moniker = %s", (SHOP_ACCOUNT,))
        conn.commit()


def test_a_non_shop_transaction_without_a_shop_is_allowed(test_args, test_pool, conn):
    svc = bank.BankService(test_args)
    svc.account.get_or_create(SHOP_ACCOUNT, 0)
    with database.cursor(conn) as cur:
        cur.execute("select id from bank.__account where moniker = %s", (SHOP_ACCOUNT,))
        account_id = cur.fetchone()["id"]
    try:
        with database.cursor(conn) as cur:
            cur.execute("insert into bank.__transaction (accountid, amount, transactiontype) "
                        "values (%s, 1, 'trade')", (account_id,))
        conn.commit()
    finally:
        conn.rollback()
        with database.cursor(conn) as cur:
            cur.execute("delete from bank.__account where moniker = %s", (SHOP_ACCOUNT,))
        conn.commit()
