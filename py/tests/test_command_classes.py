"""Command classes and the generic output filter (bbsengine6.io.filter).

The filter removes the classes a caller lists and keeps everything else. Whitespace and words are never removed,
{f6} is LAYOUT (kept by the plain-text default so wrapping works), and an unknown command is kept.
"""

import pytest

from bbsengine6.io import filter as f


def test_colour_is_removed_when_listed():
    assert f.strip("a {red} b", {f.COLOUR}) == "a  b"


def test_colour_is_kept_when_not_listed():
    assert f.strip("a {red} b", {f.ATTR}) == "a {red} b"


def test_attr_bold_is_attr():
    assert f.command_class("bold") == f.ATTR
    assert f.strip("{bold}hi{/bold}", {f.ATTR}) == "hi"


def test_inverse_and_its_close_are_attr():
    assert f.strip("{inverse}x{/inverse}", {f.ATTR}) == "x"


def test_attr_is_kept_when_only_colour_is_listed():
    assert f.strip("{bold}hi", {f.COLOUR}) == "{bold}hi"


def test_slash_all_is_colour():
    assert f.command_class("/all") == f.COLOUR
    assert f.strip("{bold}hi{/all}", {f.COLOUR}) == "{bold}hi"


def test_cursor_commands_are_removed_when_listed():
    assert f.strip("{cuu:2}up", {f.CURSOR}) == "up"


def test_screen_commands_are_removed_when_listed():
    assert f.strip("a{ed}b", {f.SCREEN}) == "ab"


def test_acs_box_drawing_is_removed_when_listed():
    assert f.strip("{acs:hline}", {f.ACS}) == ""


def test_emoji_is_removed_only_when_listed():
    assert f.strip(":fire: lit", {f.EMOJI}) == " lit"
    assert f.strip(":fire: lit", f.PLAIN_TEXT_CLASSES) == ":fire: lit"


def test_runtime_var_is_removed_when_listed():
    assert f.strip("{var:name}", {f.RUNTIME}) == ""


def test_f6_is_kept_by_the_plain_text_default():
    assert f.strip("x{f6}y", f.PLAIN_TEXT_CLASSES) == "x{f6}y"


def test_f6_is_removed_when_layout_is_listed():
    assert f.strip("x{f6}y", {f.LAYOUT}) == "xy"


def test_a_layout_removal_covers_both_forms_of_f6():
    # {f6} tokenizes as the F6 kind; the same class must drop it however it arrives.
    assert f.strip("{f6}{f6:2}", {f.LAYOUT}) == ""


def test_whitespace_around_a_removed_command_is_kept():
    assert f.strip("a {red} b", {f.COLOUR}) == "a  b"


def test_plain_words_and_whitespace_are_never_removed():
    text = "one\ttwo  three\nfour"
    assert f.strip(text, f.ALL_CLASSES) == text


def test_an_unknown_command_is_kept():
    assert f.strip("x{notacommand}y", f.ALL_CLASSES) == "x{notacommand}y"


def test_unknown_has_no_class():
    assert f.command_class("notacommand") is None


def test_the_default_plain_text_set_is_colour_attr_cursor_screen_acs():
    assert f.PLAIN_TEXT_CLASSES == frozenset({f.COLOUR, f.ATTR, f.CURSOR, f.SCREEN, f.ACS})


@pytest.mark.parametrize("name", ["red", "green", "white"])
def test_named_colours_are_colour(name):
    assert f.command_class(name) == f.COLOUR


def test_a_run_of_spaces_is_one_whitespace_token_with_its_repeat():
    import importlib

    echo = importlib.import_module("bbsengine6.io.echo")
    toks = [t for t in echo.tokenize("a   b") if t.kind == "WHITESPACE"]
    assert len(toks) == 1
    assert toks[0].repeat == 3
    assert f.strip("a   b", f.ALL_CLASSES) == "a   b"
