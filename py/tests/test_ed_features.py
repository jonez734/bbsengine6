from __future__ import annotations

import os

import pytest

from bbsengine6.ed.common import commands
from bbsengine6.ed.common.buffer import delete_char, insert_char, wrap_line
from bbsengine6.ed.common.fileops import (
    FileTooLargeError,
    load_file,
    mark_clean,
    save_file,
)
from bbsengine6.ed.common.keys import handle_key
from bbsengine6.ed.common.state import (
    BufferLine,
    EditorBuffer,
    EditorSession,
    create_editor_state,
)
from bbsengine6.ed.common.ui import status_left
from bbsengine6.ed.visual import render


class Inputs:
    def __init__(self, *values: str | None):
        self.values = list(values)

    def __call__(self) -> str | None:
        return self.values.pop(0) if self.values else None


def make_session(lines: list[str], *responses: str | None) -> EditorSession:
    state = create_editor_state(width=80, height=24, test_mode=True)
    state.buffer.lines = [BufferLine(text=line, soft_wrap=False) for line in lines]
    return EditorSession(
        windows=[state],
        input_func=Inputs(*responses),
        test_mode=True,
        screen_width=80,
        screen_height=24,
    )


def send(session: EditorSession, key: str) -> None:
    handle_key(key, session.active, session)


def test_generic_sequence_registry_and_prefix_timeout() -> None:
    state = create_editor_state(test_mode=True)
    seen: list[tuple[str, ...]] = []

    def callback(current, _session):
        seen.append(current.pending_keys)

    commands.register_command(("KEY_CTRL_K", "q"), callback)
    try:
        assert commands.dispatch_key(state, None, "\x0b")
        assert state.pending_keys == ("KEY_CTRL_K",)
        assert commands.dispatch_key(state, None, "Q")
        assert seen == [()]
        assert state.pending_keys == ()
        commands.register_command(("KEY_ALT", "q"), callback)
        assert commands.dispatch_key(state, None, "KEY_ALT")
        assert state.pending_keys == ("KEY_ALT",)
        assert commands.dispatch_key(state, None, "q")
        assert seen == [(), ()]
        commands.dispatch_key(state, None, "KEY_CTRL_K")
        commands.dispatch_key(state, None, None)
        assert state.pending_keys == ()
    finally:
        commands.unregister_command(("KEY_CTRL_K", "q"))
        commands.unregister_command(("KEY_ALT", "q"))


def test_help_consumes_dismissal_key() -> None:
    session = make_session(["text"], "dismiss")
    handle_key("KEY_F1", session.active, session)
    assert session.input_func.values == []


def test_cursor_navigation_does_not_join_lines_but_delete_does() -> None:
    state = create_editor_state(test_mode=True)
    state.buffer.lines = [BufferLine("abc"), BufferLine("def")]
    state.cursor_y, state.cursor_x = 1, 0

    handle_key("KEY_LEFT", state)
    assert (state.cursor_y, state.cursor_x) == (0, 3)
    assert [line.text for line in state.buffer.lines] == ["abc", "def"]

    state.cursor_y, state.cursor_x = 0, 3
    delete_char(state)
    assert [line.text for line in state.buffer.lines] == ["abcdef"]


def test_edits_do_not_corrupt_hard_return_marker() -> None:
    state = create_editor_state(test_mode=True)
    state.buffer.lines = [BufferLine("abc{f6}"), BufferLine("def")]
    state.cursor_x = 3
    delete_char(state)
    assert state.buffer.lines[0].text == "abcdef"

    state.buffer.lines = [BufferLine("abc{f6}")]
    state.cursor_x = 3
    handle_key("x", state)
    assert state.buffer.lines[0].text == "abcx{f6}"


def test_word_wrap_keeps_partial_word_and_cursor_offset() -> None:
    state = create_editor_state(width=16, height=24, test_mode=True)
    state.buffer.lines = [BufferLine(text="", soft_wrap=False)]

    for char in "hello abcdef":
        insert_char(state, char)
    assert len(state.buffer.lines) == 1

    # The visible prefix is 3 cells, leaving 13 text cells in a 16-cell row.
    # The next character reaches the terminal edge and moves the partial word.
    insert_char(state, "g")
    assert [line.text for line in state.buffer.lines] == ["hello", "abcdefg"]
    assert state.cursor_y == 1
    assert state.cursor_x == len("abcdefg")

    insert_char(state, "h")

    assert [line.text for line in state.buffer.lines] == ["hello", "abcdefgh"]
    assert state.buffer.lines[1].soft_wrap
    assert state.cursor_y == 1
    assert state.cursor_x == len("abcdefgh")


def test_word_wrap_moves_remaining_suffix_and_keeps_cursor_in_word() -> None:
    state = create_editor_state(width=16, height=24, test_mode=True)
    state.buffer.lines = [BufferLine(text="hello abcdefgh tail", soft_wrap=False)]
    state.cursor_x = 13  # after "hello abcdefg", in the middle of the word

    wrap_line(state)

    assert [line.text for line in state.buffer.lines] == ["hello", "abcdefgh tail"]
    assert state.cursor_y == 1
    assert state.cursor_x == 7


def test_overwrite_undo_and_redo() -> None:
    state = create_editor_state(test_mode=True)
    state.buffer.lines = [BufferLine("cat")]
    mark_clean(state)
    state.cursor_x = 1
    handle_key("KEY_INSERT", state)
    handle_key("r", state)
    assert state.buffer.lines[0].text == "crt"
    handle_key("\x1a", state)
    assert state.buffer.lines[0].text == "cat"
    assert not state.modified
    handle_key("\x12", state)
    assert state.buffer.lines[0].text == "crt"


def test_ctrl_underscore_undoes_continuous_typing_as_one_group(monkeypatch) -> None:
    now = [0.0]
    monkeypatch.setattr(commands, "_monotonic", lambda: now[0])
    state = create_editor_state(test_mode=True)
    state.buffer.lines = [BufferLine("")]
    mark_clean(state)

    handle_key("h", state)
    now[0] = 0.5
    handle_key("i", state)
    assert state.buffer.lines[0].text == "hi"

    handle_key("\x1f", state)
    assert state.buffer.lines[0].text == ""
    assert not state.modified

    handle_key("\x12", state)
    assert state.buffer.lines[0].text == "hi"


def test_typing_undo_group_starts_after_one_second_pause(monkeypatch) -> None:
    now = [0.0]
    monkeypatch.setattr(commands, "_monotonic", lambda: now[0])
    state = create_editor_state(test_mode=True)
    state.buffer.lines = [BufferLine("")]
    mark_clean(state)

    handle_key("a", state)
    now[0] = 0.5
    handle_key("b", state)
    now[0] = 1.5
    handle_key("c", state)

    handle_key("\x1f", state)
    assert state.buffer.lines[0].text == "ab"
    handle_key("\x1f", state)
    assert state.buffer.lines[0].text == ""


def test_navigation_and_commands_end_typing_undo_group(monkeypatch) -> None:
    now = [0.0]
    monkeypatch.setattr(commands, "_monotonic", lambda: now[0])
    state = create_editor_state(test_mode=True)
    state.buffer.lines = [BufferLine("")]
    mark_clean(state)

    handle_key("a", state)
    handle_key("KEY_LEFT", state)
    now[0] = 0.1
    handle_key("b", state)
    handle_key("\x1f", state)
    assert state.buffer.lines[0].text == "a"

    handle_key("KEY_INSERT", state)
    now[0] = 0.2
    handle_key("c", state)
    handle_key("\x1f", state)
    assert state.buffer.lines[0].text == "a"


def test_successful_save_resets_undo_and_redo_boundary(tmp_path) -> None:
    path = tmp_path / "document.txt"
    path.write_text("before\n", encoding="utf-8")
    state = create_editor_state(filepath=str(path), test_mode=True)
    state.buffer.lines = [BufferLine("before")]
    mark_clean(state)
    state.cursor_x = len("before")

    handle_key("!", state)
    assert state.undo_stack
    assert save_file(state)
    assert state.undo_stack == []
    assert state.redo_stack == []
    assert state.last_typing_at is None
    assert path.read_text(encoding="utf-8") == "before!\n"

    handle_key("?", state)
    handle_key("\x1f", state)
    assert state.buffer.lines[0].text == "before!"
    assert not state.modified
    handle_key("\x1f", state)
    assert state.buffer.lines[0].text == "before!"

    handle_key("?", state)
    handle_key("\x1a", state)
    assert state.redo_stack
    assert save_file(state)
    assert state.undo_stack == []
    assert state.redo_stack == []


def test_failed_save_preserves_undo_and_redo_history(tmp_path) -> None:
    state = create_editor_state(filepath=str(tmp_path), test_mode=True)
    state.buffer.lines = [BufferLine("")]
    mark_clean(state)

    handle_key("a", state)
    handle_key("KEY_LEFT", state)
    handle_key("b", state)
    handle_key("\x1a", state)
    undo_before = list(state.undo_stack)
    redo_before = list(state.redo_stack)
    assert undo_before and redo_before

    assert not save_file(state)
    assert state.undo_stack == undo_before
    assert state.redo_stack == redo_before


def test_block_copy_and_move() -> None:
    session = make_session(["one", "two", "three", "four"])
    state = session.active
    state.cursor_y = 1
    send(session, "\x0b")
    send(session, "B")
    state.cursor_y = 2
    send(session, "\x0b")
    send(session, "K")
    state.cursor_y = 4
    send(session, "\x0b")
    send(session, "C")
    assert [line.text for line in state.buffer.lines] == [
        "one", "two", "three", "four", "two", "three"
    ]
    assert [line.text for line in session.clipboard] == ["two", "three"]

    state.cursor_y = 0
    send(session, "\x0b")
    send(session, "m")
    assert [line.text for line in state.buffer.lines][:2] == ["two", "three"]


def test_block_start_notice_is_visible_then_expires(monkeypatch) -> None:
    now = [10.0]
    monkeypatch.setattr(commands.time, "monotonic", lambda: now[0])
    session = make_session(["one", "two"])
    state = session.active

    send(session, "\x0b")
    send(session, "B")
    assert state.block_start == (0, 0)
    assert state.block_end is None
    assert "Block start set" in status_left(state, width=80)

    # A new start can be repositioned while retaining the existing end.
    state.block_end = (1, 3)
    now[0] = 11.0
    state.cursor_y = 1
    send(session, "\x0b")
    send(session, "B")
    assert state.block_end == (1, 3)
    assert state.block_start == (1, 0)

    now[0] = 15.0
    assert "Block start set" not in status_left(state, width=80)
    assert state.transient_message == ""


def test_block_markers_at_same_position_clear_selection_with_notice():
    session = make_session(["one", "two"])
    state = session.active

    send(session, "\x0b")
    send(session, "B")
    send(session, "\x0b")
    send(session, "K")

    assert state.block_start is None
    assert state.block_end is None
    assert "Block cleared" in status_left(state, width=80)


def test_block_markers_on_same_line_but_different_columns_remain_set():
    session = make_session(["one"])
    state = session.active

    state.cursor_x = 0
    send(session, "\x0b")
    send(session, "B")
    state.cursor_x = 1
    send(session, "\x0b")
    send(session, "K")

    assert state.block_start == (0, 0)
    assert state.block_end == (0, 1)
    assert commands._block_bounds(state) == (0, 0)


def test_repositioned_block_start_is_used_by_move():
    session = make_session(["one", "two", "three", "four", "five"])
    state = session.active

    state.cursor_y = 0
    send(session, "\x0b")
    send(session, "B")
    state.cursor_y = 2
    send(session, "\x0b")
    send(session, "K")

    # Narrow the selection by moving only its start; keep the end at line 3.
    state.cursor_y = 1
    send(session, "\x0b")
    send(session, "B")
    assert state.block_start == (1, 0)
    assert state.block_end == (2, 0)

    state.cursor_y = len(state.buffer.lines)
    send(session, "\x0b")
    send(session, "M")
    assert [line.text for line in state.buffer.lines] == [
        "one", "four", "five", "two", "three"
    ]


def test_reversed_and_read_only_block_moves() -> None:
    session = make_session(["one", "two", "three", "four"])
    state = session.active
    state.block_start = (2, 0)
    state.block_end = (1, 0)
    state.cursor_y = 0
    send(session, "KEY_CTRL_K")
    send(session, "m")
    assert [line.text for line in state.buffer.lines] == ["two", "three", "one", "four"]

    state.block_start = (0, 0)
    state.block_end = (1, 0)
    state.buffer.lines[1].read_only = True
    before = [line.text for line in state.buffer.lines]
    state.cursor_y = 3
    send(session, "KEY_CTRL_K")
    send(session, "m")
    assert [line.text for line in state.buffer.lines] == before
    assert "read-only" in state.message


def test_replace_all_and_individual_ctrl_c() -> None:
    all_session = make_session(["cat cat", "cat"], "cat", "R", "dog", "A")
    send(all_session, "KEY_CTRL_K")
    send(all_session, "f")
    assert [line.text for line in all_session.active.buffer.lines] == ["dog dog", "dog"]

    individual = make_session(
        ["cat cat cat"], "cat", "R", "dog", "I", "y", "n", "KEY_CTRL_C"
    )
    send(individual, "KEY_CTRL_K")
    send(individual, "f")
    assert individual.active.buffer.lines[0].text == "dog cat cat"
    assert individual.active.message == "Replaced 1 match(es)"
    assert not individual.should_exit


def test_undo_restores_block_and_replacement_to_clean_state() -> None:
    block_session = make_session(["one", "two"])
    block_state = block_session.active
    mark_clean(block_state)
    block_state.block_start = (0, 0)
    block_state.block_end = (0, 3)
    block_state.cursor_y = 2
    send(block_session, "KEY_CTRL_K")
    send(block_session, "c")
    assert block_state.modified
    send(block_session, "\x1a")
    assert [line.text for line in block_state.buffer.lines] == ["one", "two"]
    assert not block_state.modified

    replace_session = make_session(["cat cat"], "cat", "R", "dog", "A")
    replace_state = replace_session.active
    mark_clean(replace_state)
    send(replace_session, "KEY_CTRL_K")
    send(replace_session, "f")
    assert replace_state.buffer.lines[0].text == "dog dog"
    send(replace_session, "\x1a")
    assert replace_state.buffer.lines[0].text == "cat cat"
    assert not replace_state.modified


def test_find_respects_block_scope_and_read_only_lines() -> None:
    session = make_session(["needle", "needle", "needle"], "needle", "K")
    state = session.active
    state.block_start = (1, 0)
    state.block_end = (1, 6)
    state.buffer.lines[1].read_only = True
    send(session, "KEY_CTRL_K")
    send(session, "f")
    assert state.cursor_y == 1
    assert not state.modified


def test_ctrl_l_repeats_last_find_forward_without_wrapping() -> None:
    session = make_session(["red red", "red"], "red", "")
    state = session.active
    send(session, "KEY_CTRL_K")
    send(session, "f")
    assert (state.cursor_y, state.cursor_x) == (0, 0)

    send(session, "\x0c")
    assert (state.cursor_y, state.cursor_x) == (0, 4)
    send(session, "\x0c")
    assert (state.cursor_y, state.cursor_x) == (1, 0)
    send(session, "\x0c")
    assert (state.cursor_y, state.cursor_x) == (1, 0)
    assert state.message == "No match"
    assert state.last_search_match is None

    send(session, "\x0c")
    assert (state.cursor_y, state.cursor_x) == (1, 0)
    assert state.message == "No match"
    assert state.last_search_match is None


def test_ctrl_l_finds_overlapping_matches() -> None:
    session = make_session(["aaaa"], "aa", "")
    state = session.active
    send(session, "KEY_CTRL_K")
    send(session, "f")
    assert state.cursor_x == 0

    send(session, "\x0c")
    assert state.cursor_x == 1


def test_ctrl_l_accepts_legacy_form_feed_key_name() -> None:
    session = make_session(["red red"], "red", "")
    state = session.active
    send(session, "KEY_CTRL_K")
    send(session, "f")
    send(session, "KEY_FF")
    assert state.cursor_x == 4


def test_ctrl_l_reuses_case_and_block_search_options() -> None:
    session = make_session(["needle", "NEEDLE", "needle"], "needle", "IK")
    state = session.active
    state.block_start = (1, 0)
    state.block_end = (1, 6)
    send(session, "KEY_CTRL_K")
    send(session, "f")
    assert (state.cursor_y, state.cursor_x) == (1, 0)

    send(session, "\x0c")
    assert (state.cursor_y, state.cursor_x) == (1, 0)
    assert state.message == "No match"


def test_ctrl_l_without_previous_search_reports_message() -> None:
    session = make_session(["needle"])
    send(session, "\x0c")
    assert session.active.message == "No previous search"


def test_window_split_and_cycle() -> None:
    session = make_session(["visible"])
    send(session, "KEY_CTRL_K")
    send(session, "o")
    assert len(session.windows) == 2
    assert session.active_index == 1
    assert session.active.buffer.lines[0].text == ""
    send(session, "KEY_CTRL_K")
    send(session, "p")
    assert session.active_index == 0
    send(session, "KEY_CTRL_K")
    send(session, "n")
    assert session.active_index == 1


def test_close_window_protects_changes_and_keeps_other_pane() -> None:
    session = make_session(["first"], "c", "d")
    send(session, "KEY_CTRL_K")
    send(session, "o")
    session.active.buffer.lines[0].text = "unsaved"
    session.active.modified = True

    send(session, "KEY_CTRL_K")
    send(session, "w")
    assert len(session.windows) == 2
    assert session.active.modified

    send(session, "KEY_CTRL_K")
    send(session, "w")
    assert len(session.windows) == 1
    assert session.active.buffer.lines[0].text == "first"
    assert not session.should_exit


def test_closing_last_window_exits_after_discard() -> None:
    session = make_session(["unsaved"], "d")
    session.active.modified = True
    send(session, "KEY_CTRL_K")
    send(session, "w")
    assert session.should_exit


def test_render_session_draws_horizontal_split(monkeypatch) -> None:
    session = make_session(["top"])
    session.windows.append(create_editor_state(width=20, height=24, test_mode=True))
    session.screen_width = 20
    session.screen_height = 12
    calls: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        render.io,
        "echo",
        lambda text="", **kwargs: calls.append((str(text), kwargs)),
    )
    monkeypatch.setattr(render.bottombar, "setbottombar", lambda *_args, **_kwargs: True)

    render.render_session(session)

    assert any("{cls}" in text for text, _kwargs in calls)
    assert any("-" * 10 in text for text, _kwargs in calls)
    assert any(text.startswith("{curpos:") for text, _kwargs in calls)
    assert all(
        kwargs.get("end") == "" and kwargs.get("wordwrap") is False
        for _text, kwargs in calls
    )


def test_render_cell_slicing_does_not_overrun_full_width_characters() -> None:
    rendered = render._slice_cells("界界", 0, 4)
    assert rendered == "界界"
    assert render._display_width(rendered) == 4
    justified = render.apply_justify("界", render.Justify.CENTER, 5)
    assert render._display_width(justified) == 5
    assert render._line_prefix(1, 1, False) == "2: "


def test_render_center_justification_and_small_terminal(monkeypatch) -> None:
    session = make_session(["x"])
    session.active.buffer.lines[0].justify = render.Justify.CENTER
    session.screen_width = 12
    session.screen_height = 10
    calls: list[str] = []
    monkeypatch.setattr(render.io, "echo", lambda text="", **_kwargs: calls.append(str(text)))
    monkeypatch.setattr(render.bottombar, "setbottombar", lambda *_args, **_kwargs: True)
    render.render_session(session)
    content = next(call for call in calls if call.startswith("1: "))
    assert render._display_width(content) == 12
    assert content.index("x") == 7

    session.windows.append(create_editor_state(width=12, height=10, test_mode=True))
    session.active_index = 1
    session.screen_height = 3
    calls.clear()
    render.render_session(session)
    assert not any(call.startswith("---") for call in calls)
    assert [
        call for call in calls if call.startswith("{curpos:")
    ] == ["{curpos:1,1}", "{curpos:2,1}", "{curpos:1,4}"]
    assert sum(1 for call in calls if len(call) == 12 and not call.strip()) == 2

    session.screen_height = 1
    calls.clear()
    render.render_session(session)
    assert not any(call.startswith("{curpos:") for call in calls)


def test_line_number_clamps_to_last_line() -> None:
    session = make_session(["one", "two"], "99")
    send(session, "KEY_CTRL_K")
    send(session, "l")
    assert session.active.cursor_y == 1


def test_line_number_on_empty_buffer_is_safe() -> None:
    session = make_session([], "5")
    send(session, "KEY_CTRL_K")
    send(session, "l")
    assert session.active.cursor_y == session.active.cursor_x == 0
    assert session.active.message == "Empty buffer"


def test_save_as_writes_and_clears_modified(tmp_path) -> None:
    target = tmp_path / "saved.txt"
    session = make_session(["hello"], str(target))
    state = session.active
    state.modified = True

    send(session, "KEY_CTRL_K")
    send(session, "s")

    assert state.filepath == str(target)
    assert target.read_bytes() == b"hello\n"
    assert not state.modified


def test_open_cancel_preserves_dirty_buffer() -> None:
    session = make_session(["unsaved"], "another.txt", "c")
    state = session.active
    state.modified = True

    send(session, "KEY_CTRL_K")
    send(session, "e")

    assert [line.text for line in state.buffer.lines] == ["unsaved"]
    assert state.filepath is None
    assert state.modified


def test_open_missing_path_starts_new_buffer_after_discard(tmp_path) -> None:
    target = tmp_path / "new.txt"
    session = make_session(["unsaved"], str(target), "d")
    state = session.active
    state.modified = True

    send(session, "KEY_CTRL_K")
    send(session, "e")

    assert state.filepath == str(target)
    assert state.buffer.lines == []
    assert not state.modified


def test_status_truncation_preserves_mode_and_syntax() -> None:
    state = create_editor_state(filepath="/a/very/long/location/example.py")
    state.modified = True
    status = status_left(state, width=28)
    assert status.startswith("I ")
    assert "Python" in status
    assert "*" in status


def test_f3_toggles_read_only_markdown_preview_without_changing_buffer():
    session = make_session(["# Heading", "**bold**"])
    state = session.active
    state.modified = True
    original_lines = [line.text for line in state.buffer.lines]
    original_history = list(state.undo_stack)

    send(session, "KEY_F3")
    assert session.render_mode == "markdown"
    assert [line.text for line in state.buffer.lines] == original_lines
    assert state.modified
    assert state.undo_stack == original_history

    send(session, "x")
    assert [line.text for line in state.buffer.lines] == original_lines
    assert state.modified
    assert "read-only" in state.transient_message.lower()

    send(session, "KEY_F3")
    assert session.render_mode == "echo"
    assert [line.text for line in state.buffer.lines] == original_lines
    send(session, "y")
    assert [line.text for line in state.buffer.lines] == original_lines
    assert "read-only" in state.transient_message.lower()
    send(session, "KEY_F3")
    assert session.render_mode == "raw"
    assert [line.text for line in state.buffer.lines] == original_lines


def test_text_prompt_places_input_origin_after_bottom_bar_label(monkeypatch):
    state = create_editor_state(test_mode=False)
    calls = []
    monkeypatch.setattr(
        commands.bottombar,
        "push",
        lambda **kwargs: calls.append(("push", kwargs)),
    )
    monkeypatch.setattr(
        commands.bottombar, "pop", lambda: calls.append(("pop", {}))
    )
    monkeypatch.setattr(commands.bottombar.terminal, "lines", lambda: 20)
    monkeypatch.setattr(commands.bottombar.terminal, "width", lambda: 80)
    monkeypatch.setattr(commands.io, "rendered_length", len)
    monkeypatch.setattr(
        commands.io,
        "echo",
        lambda text="", **kwargs: calls.append(("echo", (text, kwargs))),
    )
    monkeypatch.setattr(
        commands.io,
        "inputstring",
        lambda prompt, **kwargs: calls.append(("inputstring", (prompt, kwargs)))
        or "needle",
    )

    assert commands._prompt_text(state, None, "Search: ") == "needle"
    assert calls[0] == ("push", {"left": "Search: ", "fragments": []})
    assert calls[1][0] == "echo"
    assert calls[1][1][0] == "{curpos:20,9}"
    assert calls[2] == (
        "inputstring",
        ("", {"bottombar": False, "max_width": 70}),
    )
    assert calls[3] == ("pop", {})


def test_visual_filename_prompt_uses_util_inputfilename(monkeypatch):
    state = create_editor_state(test_mode=False)
    args = object()
    session = EditorSession(windows=[state], args=args, test_mode=False)
    calls = []

    monkeypatch.setattr(commands.bottombar, "push", lambda **kw: calls.append(("push", kw)))
    monkeypatch.setattr(commands.bottombar, "pop", lambda: calls.append(("pop", {})))
    monkeypatch.setattr(commands.bottombar.terminal, "lines", lambda: 24)
    monkeypatch.setattr(commands.bottombar.terminal, "width", lambda: 80)
    monkeypatch.setattr(commands.io, "rendered_length", len)
    monkeypatch.setattr(commands.io, "echo", lambda text="", **kw: calls.append(("echo", text, kw)))

    def fake_inputfilename(received_args, prompt, default, **kwargs):
        calls.append(("inputfilename", received_args, prompt, default, kwargs))
        return "notes.txt"

    monkeypatch.setattr(commands.util, "inputfilename", fake_inputfilename)

    assert commands._prompt_filename(state, session, "Save as: ") == "notes.txt"
    assert calls[0] == ("push", {"left": "Save as: ", "fragments": []})
    assert calls[2] == (
        "inputfilename", args, "", "", {"bottombar": False, "max_width": 69}
    )
    assert calls[-1] == ("pop", {})


@pytest.mark.parametrize(
    ("payload", "newline", "final_newline"),
    [
        (b"a\nb\n", "\n", True),
        (b"a\r\nb\r\n", "\r\n", True),
        (b"a\rb", "\r", False),
        (b"", "\n", False),
    ],
)
def test_load_save_preserves_newline_and_eof(tmp_path, payload, newline, final_newline):
    path = tmp_path / "sample.txt"
    path.write_bytes(payload)
    buffer = load_file(str(path))
    state = create_editor_state(filepath=str(path))
    state.buffer = buffer
    state.modified = True
    assert buffer.newline == newline
    assert buffer.final_newline is final_newline
    assert save_file(state)
    assert path.read_bytes() == payload
    assert state.modified is False


def test_load_file_rejects_oversize_and_invalid_utf8(tmp_path):
    too_big = tmp_path / "big.txt"
    too_big.write_bytes(b"x" * (1024 * 1024 + 1))
    with pytest.raises(FileTooLargeError):
        load_file(str(too_big))

    invalid = tmp_path / "invalid.txt"
    invalid.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        load_file(str(invalid))

    with pytest.raises(FileNotFoundError):
        load_file(str(tmp_path / "missing.txt"))

    exact = tmp_path / "exact.txt"
    exact.write_bytes(b"x" * (1024 * 1024))
    assert len(load_file(str(exact)).lines) == 1


def test_atomic_save_failure_keeps_original_and_modified(tmp_path, monkeypatch):
    path = tmp_path / "keep.txt"
    path.write_bytes(b"original\n")
    state = create_editor_state(filepath=str(path))
    state.buffer = EditorBuffer(lines=[BufferLine("changed")])
    state.modified = True

    def fail_replace(_src, _dst):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    assert not save_file(state)
    assert path.read_bytes() == b"original\n"
    assert state.modified
    assert list(tmp_path.iterdir()) == [path]


def test_save_preserves_permissions_and_refuses_read_only_file(tmp_path):
    path = tmp_path / "permissions.txt"
    path.write_bytes(b"old\n")
    path.chmod(0o640)
    state = create_editor_state(filepath=str(path))
    state.buffer = EditorBuffer(lines=[BufferLine("new")])
    state.modified = True

    assert save_file(state)
    assert path.stat().st_mode & 0o777 == 0o640

    path.chmod(0o444)
    state.buffer.lines[0].text = "refuse"
    state.modified = True
    assert not save_file(state)
    assert path.read_bytes() == b"new\n"
    assert state.modified


def test_save_through_symlink_updates_target_and_keeps_link(tmp_path):
    target = tmp_path / "target.txt"
    link = tmp_path / "link.txt"
    target.write_bytes(b"old\n")
    link.symlink_to(target)
    state = create_editor_state(filepath=str(link))
    state.buffer = EditorBuffer(lines=[BufferLine("new")])
    state.modified = True

    assert save_file(state)
    assert link.is_symlink()
    assert target.read_bytes() == b"new\n"


def test_save_symlink_loop_fails_without_raising(tmp_path):
    loop = tmp_path / "loop.txt"
    loop.symlink_to(loop)
    state = create_editor_state(filepath=str(loop))
    state.buffer = EditorBuffer(lines=[BufferLine("content")])
    state.modified = True

    assert not save_file(state)
    assert state.modified


def test_embedded_visual_cleanup_restores_only_editor_bar_scope(monkeypatch):
    from bbsengine6 import bottombar
    from bbsengine6.ed import visual
    from bbsengine6.io import terminal

    calls = []
    monkeypatch.setattr(terminal, "width", lambda: 80)
    monkeypatch.setattr(terminal, "lines", lambda: 24)
    monkeypatch.setattr(visual, "init_screen", lambda: calls.append("init"))
    monkeypatch.setattr(visual, "register_bottombar", lambda *_args: calls.append("register"))
    monkeypatch.setattr(visual, "unregister_bottombar", lambda: calls.append("unregister"))
    monkeypatch.setattr(visual.render, "render_session", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(bottombar, "push", lambda: calls.append("push"))
    monkeypatch.setattr(bottombar, "pop", lambda: calls.append("pop"))
    monkeypatch.setattr(bottombar, "shutdown", lambda: calls.append("shutdown"))

    visual.run(
        args=None,
        moniker="test",
        input_func=lambda: None,
        test_mode=False,
        standalone=False,
    )

    assert calls == ["push", "register", "unregister", "pop"]
