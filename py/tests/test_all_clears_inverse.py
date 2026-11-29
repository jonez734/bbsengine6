"""{/all} clears every attribute, inverse (SGR 7) included.

{/all} expands to ESC[0m (SGR 0, the full reset). The SGR state model treats SGR 0 as clearing the attributes, so a
{savecursor}/{restorecursor} around it cannot restore inverse after a {/all}.
"""

import importlib

echo_mod = importlib.import_module("bbsengine6.io.echo")
sgr = importlib.import_module("bbsengine6.io.sgr_state")


def _expand(text):
    return "".join(getattr(t, "text", "") or "" for t in echo_mod.echo_iter(text, wordwrap=False, raw=False))


def test_slashall_emits_the_full_reset():
    out = _expand("{/all}")
    assert "\x1b[0m" in out


def test_the_reset_clears_inverse_in_the_state_model():
    state = sgr.apply(sgr.SgrState(), "\x1b[7m")
    assert "inverse" in state.attrs
    state = sgr.apply(state, _expand("{/all}"))
    assert "inverse" not in state.attrs


def test_the_reset_clears_every_attribute_not_only_inverse():
    state = sgr.apply(sgr.SgrState(), "\x1b[1;4;7m")
    state = sgr.apply(state, _expand("{/all}"))
    assert state.attrs == frozenset()
