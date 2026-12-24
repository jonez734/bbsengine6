"""bbsengine6 startup hands postoffice a pool.

Regression: postoffice.startup_main returns False ("pool is None") when called
with neither conn nor pool, and bed startup then failed. The call must pass the
same target pool the stage_one step uses.
"""

import importlib
import inspect
import pathlib

import pytest

startup_main = importlib.import_module("bbsengine6.startup.main")


@pytest.mark.unit
def test_postoffice_call_passes_target_pool():
    bootstrap_src = inspect.getsource(startup_main._bootstrap_main)
    helper_src = inspect.getsource(startup_main._run_enabled_project_startups)
    assert "_run_enabled_project_startups(args, bed_config, target_pool)" in bootstrap_src
    assert '"startup", package=package, pool=pool' in helper_src


@pytest.mark.unit
def test_os_is_imported_where_the_diagnostic_uses_it():
    """The pre-flight diagnostic reads os.environ; the module must import os."""
    import ast

    tree = ast.parse(pathlib.Path(startup_main.__file__).read_text(encoding="utf-8"))
    imported = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    used = any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "os"
               for n in ast.walk(tree))
    assert (not used) or ("os" in imported), "startup/main.py uses os without importing it"
