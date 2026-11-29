"""completemoniker: a tab completer for moniker prompts, following inputstring's contract.

The completer is called as completer(word, curpos=..., **kwargs) and returns a list.
Tests use a scratch table in the test database, never engine.__member.
"""

import importlib

import pytest
from psycopg import sql

cm = importlib.import_module("bbsengine6.io.completemoniker")


@pytest.fixture
def scratch(db_connection):
    """A scratch table with monikers and loginids; dropped on teardown."""
    with db_connection.cursor() as cur:
        cur.execute("drop schema if exists cm_test cascade")
        cur.execute("create schema cm_test")
        cur.execute("create extension if not exists citext with schema cm_test")
        cur.execute(
            "create table cm_test.scratch (loginid text, moniker citext)"
        )
        cur.executemany(
            "insert into cm_test.scratch (loginid, moniker) values (%s, %s)",
            [
                ("alice", "Alice"),
                ("albert", "albert"),
                ("bob", "Bob"),
                ("alfred", "Alfred"),
                ("alicia", "alicia"),
                ("carol", "Carol"),
                ("alice2", "Alice"),  # duplicate moniker, must appear once
            ],
        )
    db_connection.commit()
    yield db_connection
    with db_connection.cursor() as cur:
        cur.execute("drop schema if exists cm_test cascade")
    db_connection.commit()


def test_prefix_match_is_case_insensitive_and_sorted(scratch):
    c = cm.completemoniker(scratch, "cm_test.scratch", ["moniker"])
    assert c("al") == ["albert", "Alfred", "Alice", "alicia"]


def test_empty_word_lists_every_distinct_value(scratch):
    c = cm.completemoniker(scratch, "cm_test.scratch", ["moniker"])
    matches = c("")
    assert sorted(m.lower() for m in matches) == sorted(
        {"alice", "albert", "bob", "alfred", "alicia", "carol"}
    )
    assert len(matches) == len(set(m.lower() for m in matches))


def test_no_match_returns_empty_list(scratch):
    c = cm.completemoniker(scratch, "cm_test.scratch", ["moniker"])
    assert c("zzz") == []


def test_several_columns_are_unioned_and_distinct(scratch):
    c = cm.completemoniker(scratch, "cm_test.scratch", ["loginid", "moniker"])
    matches = c("al")
    # loginid 'alice' and moniker 'Alice' are the same string case-insensitively;
    # the result must not repeat it.
    lower = [m.lower() for m in matches]
    assert len(lower) == len(set(lower))
    assert "alice" in lower and "alfred" in lower and "alicia" in lower


def test_accepts_word_from_inputstring_contract_kwargs(scratch):
    c = cm.completemoniker(scratch, "cm_test.scratch", ["moniker"])
    # inputstring passes curpos and other kwargs; they must be ignored, not fail.
    assert c("bo", curpos=2, args=None, pool=None) == ["Bob"]


def test_identifiers_are_quoted_not_interpolated(scratch):
    # A hostile table or column name must not be spliced into SQL as text.
    c = cm.completemoniker(scratch, "cm_test.scratch; drop table cm_test.scratch", ["moniker"])
    with pytest.raises(Exception):
        c("a")
    scratch.rollback()  # clear the failed transaction before checking the table
    # The scratch table must still exist.
    with scratch.cursor() as cur:
        cur.execute("select to_regclass('cm_test.scratch')")
        assert cur.fetchone()[0] is not None


def test_query_is_built_with_psycopg_sql(monkeypatch):
    """The SQL object is composed from sql.Identifier, not f-strings."""
    seen = {}

    class _Cur:
        def execute(self, query, params=None):
            seen["query"] = query
            seen["params"] = params

        def fetchall(self):
            return []

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _Conn:
        def cursor(self, *a, **k):
            return _Cur()

    c = cm.completemoniker(_Conn(), "engine.__member", ["loginid", "moniker"])
    c("a")
    assert isinstance(seen["query"], sql.Composed)
    assert seen["params"] == ("a%", "a%")


def test_where_restricts_matches_to_one_owner(scratch):
    """Ship names are completed only for the player's own ships: an optional (column, value) filter."""
    with scratch.cursor() as cur:
        cur.execute("alter table cm_test.scratch add column owner text")
        cur.execute("update cm_test.scratch set owner = 'p1' where loginid in ('alice', 'albert')")
        cur.execute("update cm_test.scratch set owner = 'p2' where loginid not in ('alice', 'albert')")
    scratch.commit()
    c = cm.completemoniker(scratch, "cm_test.scratch", ["moniker"], where=("owner", "p1"))
    assert c("al") == ["albert", "Alice"]


def test_where_without_matches_returns_empty(scratch):
    c = cm.completemoniker(scratch, "cm_test.scratch", ["moniker"], where=("loginid", "nobody"))
    assert c("") == []
