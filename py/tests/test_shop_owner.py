"""bbsengine6.shop.owner assigns and clears the owner of any shop (shop.__shop). Sysop only. The owner must be an engine
member (the shared foreign key), and the check reads engine.__member. The module names no shop and no empyre table."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbsengine6.shop import owner

SRC = Path(owner.__file__).read_text(encoding="utf-8")


def _sql_text(query):
    text = query.as_string(None) if hasattr(query, "as_string") else str(query)
    return text.replace('"', "")


def _conn(member_row=("zz_p",)):
    cur = MagicMock()
    cur.fetchone.return_value = member_row
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn, cur


@pytest.mark.unit
def test_the_module_names_no_shop_and_no_empyre_table():
    assert "ironworks" not in SRC
    assert "barbarians" not in SRC
    assert "empyre" not in SRC


@pytest.mark.unit
def test_a_non_sysop_cannot_assign_and_nothing_is_written():
    conn, cur = _conn()
    assert owner.assign(conn, "market", "zz_p", sysop=False)["success"] is False
    cur.execute.assert_not_called()


@pytest.mark.unit
def test_the_owner_check_reads_engine_member_not_empyre_player():
    conn, cur = _conn()
    owner.assign(conn, "market", "zz_p", sysop=True)
    check = cur.execute.call_args_list[0]
    sql = _sql_text(check.args[0])
    assert "engine.__member" in sql
    assert "empyre" not in sql


@pytest.mark.unit
def test_an_unknown_member_is_refused_with_a_clear_message_and_nothing_is_written():
    conn, cur = _conn(member_row=None)
    result = owner.assign(conn, "market", "zz_nobody", sysop=True)
    assert result["success"] is False
    assert result["message"] == "no member named zz_nobody"
    assert not any("update" in c.args[0] for c in cur.execute.call_args_list)


@pytest.mark.unit
def test_a_sysop_assigns_the_owner_of_the_named_shop():
    conn, cur = _conn()
    result = owner.assign(conn, "market", "zz_p", sysop=True)
    assert result["success"] is True
    update = [c for c in cur.execute.call_args_list if "update shop.__shop" in _sql_text(c.args[0]).lower()][0]
    assert update.args[1][0] == "zz_p"
    assert update.args[1][2] == "market"


@pytest.mark.unit
def test_a_sysop_clears_the_owner_of_the_named_shop():
    conn, cur = _conn()
    assert owner.clear(conn, "market", sysop=True)["success"] is True
    update = [c for c in cur.execute.call_args_list if "update shop.__shop" in _sql_text(c.args[0]).lower()][0]
    assert update.args[1][2] == "market"
    assert "ownermoniker" in _sql_text(update.args[0])


@pytest.mark.unit
def test_a_non_sysop_cannot_clear():
    conn, cur = _conn()
    assert owner.clear(conn, "market", sysop=False)["success"] is False
    cur.execute.assert_not_called()
