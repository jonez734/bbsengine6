"""A provisioned member role inherits its group roles, so membership in a game role grants the game's tables.

Checks the role ensure_login_role creates: it must be INHERIT, not NOINHERIT. Without inheritance, membership in
empyre_member or casino_member gives the member no game privileges. Uses a throwaway role on zoid6test and removes it.
"""

import argparse

import pytest

from bbsengine6 import database, pgrole

DBNAME = "zoid6test"
TEST_MEMBER = "inheritprobe_member"


@pytest.fixture
def conn():
    args = argparse.Namespace(databasename=DBNAME, databasehost="localhost", databaseport=5432,
                              databaseuser=None, databasepassword=None, debug=False)
    try:
        pool = database.getpool(args, dbname=DBNAME)
        with database.connect(args, pool=pool) as c:
            yield c
            with c.cursor() as cur:
                cur.execute("delete from engine.pgrole where membermoniker = %s", (TEST_MEMBER,))
                cur.execute("delete from engine.__member where moniker = %s", (TEST_MEMBER,))
                cur.execute("drop role if exists m_" + TEST_MEMBER)
            c.commit()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"no test database: {exc}")


def test_a_provisioned_member_role_inherits(conn):
    args = argparse.Namespace(databasename=DBNAME, databasehost="localhost", databaseport=5432,
                              databaseuser=None, databasepassword=None, debug=False)
    with conn.cursor() as cur:
        cur.execute("insert into engine.__member(moniker, loginid, email) values (%s, %s, %s) on conflict do nothing",
                    (TEST_MEMBER, TEST_MEMBER, TEST_MEMBER + "@example.invalid"))
    conn.commit()
    rolname = pgrole.ensure_login_role(args, TEST_MEMBER, conn=conn)
    conn.commit()
    assert rolname
    with conn.cursor() as cur:
        cur.execute("select rolinherit from pg_roles where rolname = %s", (rolname,))
        assert cur.fetchone()[0] is True, f"{rolname} is NOINHERIT; it cannot use its game role's grants"
