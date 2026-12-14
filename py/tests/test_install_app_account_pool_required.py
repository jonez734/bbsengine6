"""install_app_account takes its pool from the caller. bbsengine6 names no game's pool: there is no default.

Every install (empyre, casino) passes its own pool. A call without one is a TypeError, not a silent zoid6_bank.
"""

import inspect
from unittest.mock import MagicMock

import pytest

from bbsengine6.bank.bank import BankService


def test_pool_has_no_default():
    param = inspect.signature(BankService.install_app_account).parameters["pool"]
    assert param.default is inspect.Parameter.empty


def test_calling_without_a_pool_is_refused():
    svc = BankService(MagicMock(debug=False, databasename="zoid6test"))
    with pytest.raises(TypeError):
        svc.install_app_account("empyre", 100)


def test_the_module_names_no_bank_account_as_a_default():
    """Docstrings may mention an example; the code must not default to a bank account."""
    import ast
    import textwrap
    import bbsengine6.bank.bank as mod
    tree = ast.parse(textwrap.dedent(inspect.getsource(mod.BankService.install_app_account)))
    code = "".join(ast.unparse(n) for n in tree.body[0].body[1:])
    assert "zoid6_bank" not in code
