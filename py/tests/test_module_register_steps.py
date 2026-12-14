"""bbsengine6.module.register_steps: register a fixed set of runmodule steps, then require registration.

Generic: the caller passes the step names and their package; bbsengine6 names no game. Each step's callbacks are
registered from the module itself, so a step that lacks a callback is refused before anything is registered.
"""

import types
from pathlib import Path

import pytest

from bbsengine6 import module as bbs_module

SRC = Path(bbs_module.__file__).read_text(encoding="utf-8")


def _fake_pkg(monkeypatch, name, steps):
    """A fake package with one module per step, each providing the four callbacks."""
    import sys

    pkg = types.ModuleType(name)
    pkg.__path__ = []
    sys.modules[name] = pkg
    for step in steps:
        m = types.ModuleType(f"{name}.{step}")
        m.init = lambda args, **kw: True
        m.access = lambda args, op, **kw: True
        m.buildargs = lambda args, **kw: None
        m.main = lambda args, **kw: True
        sys.modules[f"{name}.{step}"] = m
        setattr(pkg, step, m)
    return pkg


@pytest.fixture(autouse=True)
def _restore():
    prior = bbs_module.get_require_registration()
    yield
    bbs_module.set_require_registration(prior)


@pytest.mark.unit
def test_the_module_names_no_game():
    for word in ("empyre", "casino", "ironworks", "market", "zoid6"):
        assert word not in SRC.lower(), word


@pytest.mark.unit
def test_register_steps_registers_each_step_under_its_prefixed_name(monkeypatch):
    _fake_pkg(monkeypatch, "fakegame.install", ["alpha", "beta"])
    bbs_module.register_steps("fakegame.install", ["alpha", "beta"], "install")
    assert bbs_module.is_module_registered("fakegame.install.alpha")
    assert bbs_module.is_module_registered("fakegame.install.beta")


@pytest.mark.unit
def test_register_steps_turns_the_registration_gate_on(monkeypatch):
    _fake_pkg(monkeypatch, "fakegame.gate", ["alpha"])
    bbs_module.set_require_registration(False)
    bbs_module.register_steps("fakegame.gate", ["alpha"], "install")
    assert bbs_module.get_require_registration() is True


@pytest.mark.unit
def test_register_steps_refuses_a_step_without_a_callback_before_registering_any(monkeypatch):
    pkg = _fake_pkg(monkeypatch, "fakegame.bad", ["good", "broken"])
    del pkg.broken.main
    with pytest.raises(ValueError, match="broken"):
        bbs_module.register_steps("fakegame.bad", ["good", "broken"], "install")
    assert not bbs_module.is_module_registered("fakegame.bad.good")


@pytest.mark.unit
def test_register_steps_is_idempotent(monkeypatch):
    _fake_pkg(monkeypatch, "fakegame.idem", ["alpha"])
    bbs_module.register_steps("fakegame.idem", ["alpha"], "install")
    bbs_module.register_steps("fakegame.idem", ["alpha"], "install")
    assert bbs_module.is_module_registered("fakegame.idem.alpha")
