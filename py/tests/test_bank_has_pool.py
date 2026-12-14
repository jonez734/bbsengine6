"""bank.has_pool: is a named pool account funded? Generic: the caller names the pool; bbsengine6 names none.

Used by an install's precheck, before any seed is written. A pool that does not exist, or holds nothing, is not a pool.
"""

import inspect
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bbsengine6.bank import account as account_mod
from bbsengine6.bank.account import has_pool

SRC = Path(account_mod.__file__).read_text(encoding="utf-8")


def _args():
    return MagicMock(debug=False, databasename="zoid6test")


@pytest.mark.unit
def test_the_module_names_no_game_and_no_pool():
    code = "".join(
        __import__("ast").unparse(n)
        for n in __import__("ast").parse(SRC).body
        if not (isinstance(n, __import__("ast").Expr) and isinstance(n.value, __import__("ast").Constant))
    )
    for word in ("zoid6_bank", "empyre", "casino", "barbarians"):
        assert word not in code, word


@pytest.mark.unit
def test_has_pool_takes_the_pool_name_from_the_caller():
    sig = inspect.signature(has_pool)
    assert "pool" in sig.parameters
    assert sig.parameters["pool"].default is inspect.Parameter.empty


@pytest.mark.unit
def test_a_funded_pool_is_a_pool():
    with_balance = MagicMock(return_value={"balance": 9_000_000})
    with __import__("unittest.mock").mock.patch.object(account_mod.Account, "get", with_balance):
        assert has_pool(_args(), "zoid6_bank", conn=MagicMock()) is True


@pytest.mark.unit
def test_an_empty_pool_is_not_a_pool():
    with __import__("unittest.mock").mock.patch.object(account_mod.Account, "get", return_value={"balance": 0}):
        assert has_pool(_args(), "zoid6_bank", conn=MagicMock()) is False


@pytest.mark.unit
def test_a_missing_pool_account_is_not_a_pool():
    with __import__("unittest.mock").mock.patch.object(account_mod.Account, "get", return_value=None):
        assert has_pool(_args(), "zoid6_bank", conn=MagicMock()) is False


@pytest.mark.unit
def test_has_pool_reads_on_the_callers_connection():
    conn = MagicMock()
    with __import__("unittest.mock").mock.patch.object(account_mod.Account, "get", return_value={"balance": 1}) as get:
        has_pool(_args(), "zoid6_bank", conn=conn)
    assert get.call_args.kwargs.get("conn") is conn


@pytest.mark.unit
def test_has_pool_refuses_an_empty_name_before_any_read():
    with __import__("unittest.mock").mock.patch.object(account_mod.Account, "get") as get:
        with pytest.raises(ValueError):
            has_pool(_args(), "  ", conn=MagicMock())
    get.assert_not_called()
