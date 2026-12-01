"""{rvon} and {rvoff} are aliases of {inverse} and {/inverse}: same escape sequences, same state."""

import importlib

echo_mod = importlib.import_module("bbsengine6.io.echo")
sgr = importlib.import_module("bbsengine6.io.sgr_state")


def _expand(text):
    return "".join(getattr(t, "text", "") or "" for t in echo_mod.echo_iter(text, wordwrap=False, raw=False))


def test_rvon_emits_the_inverse_on_sequence():
    assert _expand("{rvon}") == "\x1b[7m"


def test_rvoff_emits_the_inverse_off_sequence():
    assert _expand("{rvoff}") == "\x1b[27m"


def test_rvon_matches_inverse_exactly():
    assert _expand("{rvon}x{rvoff}") == _expand("{inverse}x{/inverse}")


def test_rvon_sets_inverse_in_the_state_model():
    state = sgr.apply(sgr.SgrState(), _expand("{rvon}"))
    assert "inverse" in state.attrs


def test_rvoff_clears_inverse_in_the_state_model():
    state = sgr.apply(sgr.SgrState(), _expand("{rvon}"))
    state = sgr.apply(state, _expand("{rvoff}"))
    assert "inverse" not in state.attrs
