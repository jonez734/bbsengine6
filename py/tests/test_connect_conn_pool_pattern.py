"""database.connect() follows specs/CONN_POOL_PATTERN.md.

- conn and pool are read from **kwargs; neither is a declared parameter.
- A conn passed by the caller is yielded as-is: no checkout, no commit, no rollback, no return to the pool.
- Without a conn, a pool is used (passed, or getpool(args)); a checked-out connection is always returned.
- readonly= is optional, and a missing key is not an error.
- Debug output names the pool and the call site, never a stack trace or argument values; secrets are redacted.
"""

import inspect
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6 import database


def _pool(status=0):
    conn = MagicMock()
    conn.pgconn.transaction_status = status
    pool = MagicMock()
    pool.getconn.return_value = conn
    return pool, conn


def _args(debug=False):
    args = MagicMock()
    args.debug = debug
    args.databasename = "zoid6test"
    return args


# ---- signature -------------------------------------------------------------

@pytest.mark.unit
def test_connect_declares_no_conn_or_pool_parameter():
    params = inspect.signature(database.connect.__wrapped__).parameters
    assert "conn" not in params, "conn must come from **kwargs (CONN_POOL_PATTERN)"
    assert "pool" not in params, "pool must come from **kwargs (CONN_POOL_PATTERN)"
    assert any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


# ---- a conn passed by the caller ---------------------------------------------

@pytest.mark.unit
def test_a_passed_conn_is_yielded_unchanged():
    pool, conn = _pool()
    with database.connect(_args(), conn=conn) as got:
        assert got is conn


@pytest.mark.unit
def test_a_passed_conn_is_not_checked_out_of_the_pool():
    pool, conn = _pool()
    with database.connect(_args(), conn=conn, pool=pool):
        pass
    pool.getconn.assert_not_called()


@pytest.mark.unit
def test_a_passed_conn_is_not_returned_to_the_pool_or_closed():
    pool, conn = _pool()
    with database.connect(_args(), conn=conn, pool=pool):
        pass
    pool.putconn.assert_not_called()
    conn.close.assert_not_called()


@pytest.mark.unit
def test_a_passed_conn_is_not_committed_or_rolled_back_on_exit():
    pool, conn = _pool(status=2)
    with database.connect(_args(), conn=conn):
        pass
    conn.commit.assert_not_called()
    conn.rollback.assert_not_called()


@pytest.mark.unit
def test_a_passed_conn_is_left_open_when_the_block_raises():
    pool, conn = _pool()
    with pytest.raises(ValueError):
        with database.connect(_args(), conn=conn):
            raise ValueError("boom")
    conn.rollback.assert_not_called()
    conn.close.assert_not_called()


# ---- a checked-out connection ------------------------------------------------

@pytest.mark.unit
def test_a_pool_passed_in_kwargs_is_used():
    pool, conn = _pool()
    with database.connect(_args(), pool=pool):
        pass
    pool.getconn.assert_called_once()


@pytest.mark.unit
def test_a_checked_out_connection_is_returned_on_clean_exit():
    pool, conn = _pool()
    with database.connect(_args(), pool=pool):
        pass
    pool.putconn.assert_called_once_with(conn)


@pytest.mark.unit
def test_a_checked_out_connection_is_returned_when_the_block_raises():
    pool, conn = _pool()
    with pytest.raises(ValueError):
        with database.connect(_args(), pool=pool):
            raise ValueError("boom")
    pool.putconn.assert_called_once_with(conn)


@pytest.mark.unit
def test_no_pool_and_no_conn_falls_back_to_getpool():
    pool, conn = _pool()
    with patch.object(database, "getpool", return_value=pool) as gp:
        with database.connect(_args()):
            pass
    gp.assert_called_once()
    pool.putconn.assert_called_once_with(conn)


@pytest.mark.unit
def test_no_pool_and_getpool_failing_raises_a_clear_value_error():
    with patch.object(database, "getpool", side_effect=RuntimeError("no dsn")):
        with pytest.raises(ValueError, match="pool"):
            with database.connect(_args()):
                pass


# ---- readonly= -----------------------------------------------------------

@pytest.mark.unit
def test_readonly_is_optional():
    pool, conn = _pool()
    with database.connect(_args(), pool=pool):
        pass


@pytest.mark.unit
def test_readonly_passed_by_a_caller_is_accepted():
    pool, conn = _pool()
    with database.connect(_args(), pool=pool, readonly=True):
        pass


# ---- debug output --------------------------------------------------------

@pytest.mark.unit
def test_debug_output_never_contains_a_call_stack():
    pool, conn = _pool()
    with patch.object(database.io, "echo") as echo:
        with database.connect(_args(debug=True), pool=pool):
            pass
    text = " ".join(str(c.args[0]) for c in echo.call_args_list)
    assert "call stack" not in text
    assert "Traceback" not in text
    assert "format_stack" not in text


@pytest.mark.unit
def test_debug_output_never_contains_a_secret_argument():
    pool, conn = _pool()
    with patch.object(database.io, "echo") as echo:
        with database.connect(_args(debug=True), pool=pool, password="hunter2"):
            pass
    text = " ".join(str(c.args[0]) for c in echo.call_args_list)
    assert "hunter2" not in text


@pytest.mark.unit
def test_the_connect_error_message_is_an_f_string():
    """The 100-series message named {e} literally in HEAD; it must interpolate."""
    src = inspect.getsource(database.connect.__wrapped__)
    assert 'f"bbsengine6.database.connect.100' in src
