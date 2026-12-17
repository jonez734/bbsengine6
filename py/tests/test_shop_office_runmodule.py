"""shop.office runs as a runmodule module: its four callbacks match the stub signatures, and buildargs does not raise.

A NameError in buildargs (a reference to a name never imported) made runmodule return False, so the office never ran. This
test calls buildargs and the callbacks directly, which would have caught it.
"""

import argparse
import importlib
import inspect

import pytest

office = importlib.import_module("bbsengine6.shop.office")


def _args():
    return argparse.Namespace(debug=False, argv=[], databasename="zoid6test")


@pytest.mark.unit
def test_the_four_callbacks_match_the_bbsengine6_stub_signatures():
    from bbsengine6.module import check_signature, _stub_init, _stub_access, _stub_buildargs, _stub_main

    for name, stub in (("init", _stub_init), ("access", _stub_access),
                       ("buildargs", _stub_buildargs), ("main", _stub_main)):
        check_signature(getattr(office, name), stub, name=name)


@pytest.mark.unit
def test_buildargs_returns_none_and_does_not_raise():
    assert office.buildargs(_args()) is None


@pytest.mark.unit
def test_init_and_access_are_booleans_for_the_run_operation():
    assert office.init(_args()) is True
    assert office.access(_args(), "run") is True


@pytest.mark.unit
def test_the_module_references_no_undefined_name():
    import ast
    import builtins
    tree = ast.parse(inspect.getsource(office))
    defined = set(dir(builtins))
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            defined.add(n.name)
        if isinstance(n, ast.arg):
            defined.add(n.arg)
        if isinstance(n, ast.ExceptHandler) and n.name:
            defined.add(n.name)
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            defined.update((a.asname or a.name).split(".")[0] for a in n.names)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            defined.add(n.id)
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    assert not (used - defined), sorted(used - defined)
