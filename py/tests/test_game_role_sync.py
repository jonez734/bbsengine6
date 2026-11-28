"""engine.syncpgrolegroups keeps a member's game roles in step with the EMPYRE and CASINO flags.

A member who holds the flag is granted the game role (empyre_member / casino_member); clearing the flag revokes it.
Runs against the test database (zoid6test) and skips when it is unreachable.
"""

import argparse

import pytest

from bbsengine6 import database

DBNAME = "zoid6test"


@pytest.fixture
def conn():
    args = argparse.Namespace(databasename=DBNAME, databasehost="localhost", databaseport=5432,
                              databaseuser=None, databasepassword=None, debug=False)
    try:
        pool = database.getpool(args, dbname=DBNAME)
        with database.connect(args, pool=pool) as c:
            yield c
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"no test database: {exc}")


def _member_of(conn, member_role, game_role):
    with conn.cursor() as cur:
        cur.execute("select pg_has_role(%s, %s, 'MEMBER')", (member_role, game_role))
        return cur.fetchone()[0]


def _set_flag(conn, moniker, flag, value):
    with conn.cursor() as cur:
        cur.execute(
            "insert into engine.map_member_flag(moniker, name, value) values (%s, %s, %s) "
            "on conflict (moniker, name) do update set value = excluded.value",
            (moniker, flag, value),
        )


def _role_for(conn, moniker):
    with conn.cursor() as cur:
        cur.execute("select rolname from engine.pgrole where membermoniker = %s", (moniker,))
        row = cur.fetchone()
    return row[0] if row else None


def test_the_game_role_is_granted_when_the_flag_is_set(conn):
    moniker = "opencode"  # a member with a provisioned pgrole row on zoid6test
    role = _role_for(conn, moniker)
    assert role, "the test member has no pgrole row"
    _set_flag(conn, moniker, "EMPYRE", True)
    with conn.cursor() as cur:
        cur.execute("select engine.syncpgrolegroups(%s)", (moniker,))
    conn.commit()
    assert _member_of(conn, role, "empyre_member")
    _set_flag(conn, moniker, "EMPYRE", False)
    with conn.cursor() as cur:
        cur.execute("select engine.syncpgrolegroups(%s)", (moniker,))
    conn.commit()
    assert not _member_of(conn, role, "empyre_member")


def test_casino_follows_the_casino_flag_independently(conn):
    moniker = "opencode"
    role = _role_for(conn, moniker)
    assert role
    _set_flag(conn, moniker, "CASINO", True)
    _set_flag(conn, moniker, "EMPYRE", False)
    with conn.cursor() as cur:
        cur.execute("select engine.syncpgrolegroups(%s)", (moniker,))
    conn.commit()
    assert _member_of(conn, role, "casino_member")
    assert not _member_of(conn, role, "empyre_member")
    _set_flag(conn, moniker, "CASINO", False)
    with conn.cursor() as cur:
        cur.execute("select engine.syncpgrolegroups(%s)", (moniker,))
    conn.commit()
    assert not _member_of(conn, role, "casino_member")


def test_a_game_role_membership_passes_its_grants_through(conn):
    """The membership must inherit: a member of empyre_member gets the empyre grants, not only the membership."""
    moniker = "opencode"
    role = _role_for(conn, moniker)
    assert role
    _set_flag(conn, moniker, "EMPYRE", True)
    with conn.cursor() as cur:
        cur.execute("select engine.syncpgrolegroups(%s)", (moniker,))
    conn.commit()
    with conn.cursor() as cur:
        cur.execute("select has_table_privilege(%s, 'empyre.__player', 'INSERT')", (role,))
        assert cur.fetchone()[0] is True, f"{role} is a member of empyre_member but does not get its grants"
    _set_flag(conn, moniker, "EMPYRE", False)
    with conn.cursor() as cur:
        cur.execute("select engine.syncpgrolegroups(%s)", (moniker,))
    conn.commit()
