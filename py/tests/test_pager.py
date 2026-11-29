"""The pager: page_lines() yields lines and Pause markers with no terminal I/O; handle_key() maps a key to an action.

The caller reads keys (getch) and sends each key back into the generator with send(). Nothing here touches a terminal.
"""

import importlib

import pytest

pager = importlib.import_module("bbsengine6.io.pager")
Pause = pager.Pause
page_lines = pager.page_lines
handle_key = pager.handle_key
NEXT_PAGE, NEXT_LINE, QUIT, HELP, IGNORE = "next_page", "next_line", "quit", "help", "ignore"


def lines(n):
    return [f"line {i}" for i in range(n)]


def drive(n, page_size, keys):
    """Run the generator, answering each Pause with the next key. Returns (echoed lines, pauses seen)."""
    gen = page_lines(lines(n), page_size)
    out, pauses = [], 0
    key_iter = iter(keys)
    item = next(gen, None)
    while item is not None:
        if isinstance(item, Pause):
            pauses += 1
            key = next(key_iter, "q")
            action = handle_key(key)
            if action == QUIT:
                break
            if action == HELP:
                item = gen.send(HELP)
                continue
            item = gen.send(action)
            continue
        out.append(item)
        item = next(gen, None)
    return out, pauses


# ---- page_lines ---------------------------------------------------------

def test_yields_every_line_when_the_file_fits_one_page():
    out, pauses = drive(3, 20, [])
    assert out == lines(3)
    assert pauses == 0


def test_pauses_at_each_page_boundary_only_when_more_lines_follow():
    """5 lines, page of 2: pause after line 2 and after line 4 (more lines follow); no pause after the last line."""
    out, pauses = drive(5, 2, [" ", " "])
    assert pauses == 2
    assert out == lines(5)


def test_page_size_zero_means_no_paging():
    out, pauses = drive(7, 0, [])
    assert out == lines(7)
    assert pauses == 0


def test_a_pause_is_a_marker_not_a_line():
    gen = page_lines(lines(3), 1)
    first = next(gen)
    assert first == "line 0"
    second = next(gen)
    assert isinstance(second, Pause)


# ---- keys ---------------------------------------------------------------

def test_space_is_next_page():
    assert handle_key(" ") == NEXT_PAGE


def test_enter_is_next_line():
    assert handle_key("KEY_ENTER") == NEXT_LINE


@pytest.mark.parametrize("key", ["q", "Q"])
def test_q_quits_in_either_case(key):
    assert handle_key(key) == QUIT


@pytest.mark.parametrize("key", ["?", "KEY_F1", "KEY_HELP"])
def test_question_mark_and_both_help_names_show_help(key):
    assert handle_key(key) == HELP


@pytest.mark.parametrize("key", [None, "a", "KEY_UP", "x", "KEY_F2"])
def test_timeouts_and_other_keys_are_ignored(key):
    assert handle_key(key) == IGNORE


def test_help_does_not_advance_the_page():
    out, pauses = drive(4, 2, ["?", " "])
    assert pauses == 2, "the help key redraws the same pause; only space moves on"
    assert out == lines(4)


def test_enter_moves_one_line_then_pauses_again():
    gen = page_lines(lines(4), 2)
    assert next(gen) == "line 0"
    assert next(gen) == "line 1"
    assert isinstance(next(gen), Pause)
    assert gen.send(NEXT_LINE) == "line 2"
