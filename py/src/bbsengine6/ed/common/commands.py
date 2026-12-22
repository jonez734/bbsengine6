"""Editor-local key-sequence dispatcher and built-in commands.

Key bindings are tuples so adding a command does not require adding another
branch to the input loop.  The module deliberately does not modify the global
``bbsengine6.io`` key map.
"""

from __future__ import annotations

import copy
import re
import time
from collections.abc import Callable
from pathlib import Path

from bbsengine6 import bottombar, io, util

from . import buffer, fileops
from .state import BufferLine, BufferSnapshot, EditorBuffer, EditorSession, EditorState

Command = Callable[[EditorState, EditorSession | None], None]
COMMANDS: dict[tuple[str, ...], Command] = {}
_PREFIX = ("KEY_CTRL_K",)
UNDO_TYPING_PAUSE = 1.0


def register_command(sequence: tuple[str, ...], callback: Command) -> None:
    """Register or replace an editor command for a one- or multi-key sequence."""
    if not sequence or not all(sequence):
        raise ValueError("a key sequence must contain non-empty key names")
    COMMANDS[tuple(_normalize_key(key) for key in sequence)] = callback


def unregister_command(sequence: tuple[str, ...]) -> None:
    COMMANDS.pop(tuple(_normalize_key(key) for key in sequence), None)


def _normalize_key(key: str) -> str:
    if key == "\x0b":
        return "KEY_CTRL_K"
    if key == "\x1a":
        return "KEY_CTRL_Z"
    if key == "\x1f":
        return "KEY_CTRL_UNDERSCORE"
    if key in ("\x0c", "KEY_FF", "CTRL_L"):
        return "KEY_CTRL_L"
    if key == "\x12":
        return "KEY_CTRL_R"
    if key == "\x03":
        return "KEY_CTRL_C"
    if len(key) == 1:
        return key.lower()
    return key


def _snapshot(state: EditorState) -> BufferSnapshot:
    return BufferSnapshot(
        lines=copy.deepcopy(state.buffer.lines),
        newline=state.buffer.newline,
        final_newline=state.buffer.final_newline,
        cursor_x=state.cursor_x,
        cursor_y=state.cursor_y,
    )


def _restore(state: EditorState, snapshot: BufferSnapshot) -> None:
    state.buffer.lines = copy.deepcopy(snapshot.lines)
    state.buffer.newline = snapshot.newline
    state.buffer.final_newline = snapshot.final_newline
    state.cursor_x = snapshot.cursor_x
    state.cursor_y = snapshot.cursor_y
    state.last_search_match = None
    state.last_search_anchor = None
    clean = state.clean_snapshot
    state.modified = not (
        clean is not None
        and state.buffer.lines == clean.lines
        and state.buffer.newline == clean.newline
        and state.buffer.final_newline == clean.final_newline
    )


def _changed(state: EditorState, snapshot: BufferSnapshot) -> bool:
    return (
        state.buffer.lines != snapshot.lines
        or state.buffer.newline != snapshot.newline
        or state.buffer.final_newline != snapshot.final_newline
    )


def _monotonic() -> float:
    return time.monotonic()


def _end_typing_group(state: EditorState) -> None:
    state.last_typing_at = None


def _run(state: EditorState, callback: Command, session: EditorSession | None) -> None:
    _end_typing_group(state)
    if (
        session is not None
        and session.render_mode != "raw"
        and callback not in RENDER_PREVIEW_COMMANDS
    ):
        _set_transient_message(state, f"{session.render_mode.title()} preview is read-only")
        return
    before = _snapshot(state)
    callback(state, session)
    if _changed(state, before):
        state.last_search_match = None
        state.last_search_anchor = None
        if callback not in (_undo, _redo):
            state.undo_stack.append(before)
            state.redo_stack.clear()


def record_buffer_edit(
    state: EditorState,
    operation: Callable[[], None],
    *,
    group_typing: bool = False,
) -> None:
    """Apply a direct edit and record an undo checkpoint if it changed text.

    Consecutive printable-key edits within ``UNDO_TYPING_PAUSE`` share the
    checkpoint created by the first character in their typing group.
    """
    now = _monotonic() if group_typing else None
    continues_typing = (
        group_typing
        and state.last_typing_at is not None
        and now is not None
        and now - state.last_typing_at < UNDO_TYPING_PAUSE
    )
    if not group_typing:
        _end_typing_group(state)

    before = _snapshot(state)
    operation()
    if _changed(state, before):
        if not continues_typing:
            state.undo_stack.append(before)
        state.redo_stack.clear()
        state.last_search_match = None
        state.last_search_anchor = None
        state.last_typing_at = now if group_typing else None
    else:
        _end_typing_group(state)


def dispatch_key(state: EditorState, session: EditorSession | None, key: str | None) -> bool:
    """Consume a key if it belongs to a registered command sequence."""
    if key is None:
        state.pending_keys = ()
        state.ctrl_k_mode = False
        return False

    key = _normalize_key(key)
    pending = tuple(_normalize_key(k) for k in state.pending_keys)
    sequence = pending + (key,)
    callback = COMMANDS.get(sequence)
    if callback is not None:
        state.pending_keys = ()
        state.ctrl_k_mode = False
        _run(state, callback, session)
        return True

    if any(candidate[: len(sequence)] == sequence for candidate in COMMANDS):
        state.pending_keys = sequence
        state.ctrl_k_mode = sequence == _PREFIX
        return True

    if pending:
        state.pending_keys = ()
        state.ctrl_k_mode = False
        io.echo("{bell}", end="", flush=True)
        return True

    callback = COMMANDS.get((key,))
    if callback is not None:
        _run(state, callback, session)
        return True
    return False


def _prompt_text(state: EditorState, session: EditorSession | None, prompt: str) -> str | None:
    if session is not None and session.test_mode:
        return session.input_func() if session.input_func else None
    if state.test_mode:
        return None
    try:
        bottombar.push(left=prompt, fragments=[])
        prompt_width = io.rendered_length(prompt)
        bar_width = max(1, bottombar.terminal.width() - 2)
        input_width = max(1, bar_width - prompt_width)
        prompt_col = prompt_width + 1
        io.echo(
            f"{{curpos:{bottombar.terminal.lines()},{prompt_col}}}",
            end="",
            wordwrap=False,
            flush=True,
        )
        return io.inputstring("", bottombar=False, max_width=input_width)
    finally:
        bottombar.pop()


def _prompt_filename(
    state: EditorState,
    session: EditorSession | None,
    prompt: str,
    verify=None,
) -> str | None:
    if session is not None and session.test_mode:
        return session.input_func() if session.input_func else None
    if state.test_mode:
        return None
    try:
        bottombar.push(left=prompt, fragments=[])
        prompt_width = io.rendered_length(prompt)
        bar_width = max(1, bottombar.terminal.width() - 2)
        input_width = max(1, bar_width - prompt_width)
        io.echo(
            f"{{curpos:{bottombar.terminal.lines()},{prompt_width + 1}}}",
            end="",
            wordwrap=False,
            flush=True,
        )
        inputfilename_kwargs = {"bottombar": False, "max_width": input_width}
        if verify is not None:
            inputfilename_kwargs["verify"] = verify
        return util.inputfilename(
            session.args if session is not None else None,
            "",
            "",
            **inputfilename_kwargs,
        )
    finally:
        bottombar.pop()


def _prompt_key(state: EditorState, session: EditorSession | None, prompt: str) -> str | None:
    if session is not None and session.test_mode:
        return session.input_func() if session.input_func else None
    if state.test_mode:
        return None
    try:
        bottombar.push(left=prompt, fragments=[])
        return io.getch(timeout=None)
    except KeyboardInterrupt:
        return "KEY_CTRL_C"
    finally:
        bottombar.pop()


def _confirm_dirty(state: EditorState, session: EditorSession | None) -> bool:
    if not state.modified:
        return True
    if state.test_mode and (session is None or session.input_func is None):
        return True
    choice = _prompt_key(state, session, "Modified: save, discard, cancel? (s/d/c) ")
    choice = (choice or "").lower()
    if choice == "d":
        return True
    if choice == "s":
        return _save_as_needed(state, session)
    return False


def _save_as_needed(state: EditorState, session: EditorSession | None) -> bool:
    target = state.filepath
    if not target:
        target = _prompt_filename(
            state,
            session,
            "{promptcolor}Save as:{inputcolor} ",
            verify=_verify_save_directory,
        )
        if not target:
            state.message = "Save cancelled"
            return False
    if state.filepath != target and Path(target).exists():
        choice = _prompt_key(state, session, f"Overwrite {target}? (y/N) ")
        if (choice or "").lower() != "y":
            state.message = "Save cancelled"
            return False
    old_path = state.filepath
    state.filepath = str(target)
    if fileops.save_file(state):
        state.message = f"Saved {state.filepath}"
        return True
    state.filepath = old_path
    state.message = f"Could not save {target}"
    return False


def _verify_save_directory(filename: str, **kwargs) -> bool:
    """Use util's directory verifier for a Save As destination's parent."""
    return util.verify_dir_exists_writable(str(Path(filename).parent), **kwargs)


def _move_left(state: EditorState, session: EditorSession | None) -> None:
    if session is not None and session.render_mode != "raw":
        return
    if state.cursor_x > 0:
        state.cursor_x -= 1
    elif state.cursor_y > 0:
        state.cursor_y -= 1
        state.cursor_x = len(_visible_text(state.buffer.lines[state.cursor_y].text))


def _move_right(state: EditorState, session: EditorSession | None) -> None:
    if session is not None and session.render_mode != "raw":
        return
    line = buffer.get_line(state)
    if line is None:
        return
    length = len(_visible_text(line.text))
    if state.cursor_x < length:
        state.cursor_x += 1
    elif state.cursor_y + 1 < len(state.buffer.lines):
        state.cursor_y += 1
        state.cursor_x = 0


def _move_vertical(
    state: EditorState, amount: int, session: EditorSession | None = None
) -> None:
    if session is not None and session.render_mode != "raw":
        state.preview_scroll_offset = max(0, state.preview_scroll_offset + amount)
        if state.preview_line_count:
            state.preview_scroll_offset = min(
                state.preview_scroll_offset,
                state.preview_line_count - max(1, state.height),
            )
        return
    if not state.buffer.lines:
        return
    state.cursor_y = max(0, min(len(state.buffer.lines) - 1, state.cursor_y + amount))
    line = state.buffer.lines[state.cursor_y]
    state.cursor_x = min(state.cursor_x, len(_visible_text(line.text)))


def _visible_text(text: str) -> str:
    return text.removesuffix("{f6}")


def _move_up(state: EditorState, session: EditorSession | None) -> None:
    _move_vertical(state, -1, session)


def _move_down(state: EditorState, session: EditorSession | None) -> None:
    _move_vertical(state, 1, session)


def _page_up(state: EditorState, session: EditorSession | None) -> None:
    amount = max(1, state.height - 1)
    _move_vertical(state, -amount, session)
    if session is None or session.render_mode == "raw":
        state.scroll_offset = max(0, state.scroll_offset - amount)


def _page_down(state: EditorState, session: EditorSession | None) -> None:
    amount = max(1, state.height - 1)
    _move_vertical(state, amount, session)
    if session is None or session.render_mode == "raw":
        max_scroll = max(0, len(state.buffer.lines) - max(1, state.height))
        state.scroll_offset = min(max_scroll, state.scroll_offset + amount)


def _home(state: EditorState, session: EditorSession | None) -> None:
    if session is not None and session.render_mode != "raw":
        state.preview_scroll_offset = 0
        return
    state.cursor_x = 0


def _end(state: EditorState, session: EditorSession | None) -> None:
    if session is not None and session.render_mode != "raw":
        state.preview_scroll_offset = max(
            0, state.preview_line_count - max(1, state.height)
        )
        return
    line = buffer.get_line(state)
    state.cursor_x = len(_visible_text(line.text)) if line else 0


def _backspace(state: EditorState, _session: EditorSession | None) -> None:
    buffer.backspace(state)


def _delete(state: EditorState, _session: EditorSession | None) -> None:
    buffer.delete_char(state)


def _enter(state: EditorState, _session: EditorSession | None) -> None:
    buffer.split_line(state)


def _insert_tab(state: EditorState, _session: EditorSession | None) -> None:
    buffer.insert_char(state, "\t")


def _toggle_overwrite(state: EditorState, _session: EditorSession | None) -> None:
    state.overwrite_mode = not state.overwrite_mode


def _toggle_render_mode(state: EditorState, session: EditorSession | None) -> None:
    if session is None:
        state.message = "Render mode toggle requires an editor session"
        return
    modes = ("raw", "markdown", "echo")
    session.render_mode = modes[(modes.index(session.render_mode) + 1) % len(modes)]
    for window in session.windows:
        window.preview_scroll_offset = 0
    notice = {
        "raw": "Raw source (editable)",
        "markdown": "Markdown preview (read-only)",
        "echo": "Echo preview (read-only)",
    }[session.render_mode]
    _set_transient_message(state, notice)


def _undo(state: EditorState, _session: EditorSession | None) -> None:
    if not state.undo_stack:
        state.message = "Nothing to undo"
        return
    current = _snapshot(state)
    previous = state.undo_stack.pop()
    state.redo_stack.append(current)
    _restore(state, previous)


def _redo(state: EditorState, _session: EditorSession | None) -> None:
    if not state.redo_stack:
        state.message = "Nothing to redo"
        return
    current = _snapshot(state)
    following = state.redo_stack.pop()
    state.undo_stack.append(current)
    _restore(state, following)


def _block_bounds(state: EditorState) -> tuple[int, int] | None:
    if state.block_start is None or state.block_end is None:
        return None
    first = min(state.block_start[0], state.block_end[0])
    last = max(state.block_start[0], state.block_end[0])
    if not state.buffer.lines:
        return None
    return max(0, first), min(len(state.buffer.lines) - 1, last)


def _mark_block_start(state: EditorState, _session: EditorSession | None) -> None:
    state.block_start = (state.cursor_y, state.cursor_x)
    if _clear_collapsed_block(state):
        return
    _set_transient_message(state, "Block start set — Ctrl-K K marks the end")


def _mark_block_end(state: EditorState, _session: EditorSession | None) -> None:
    state.block_end = (state.cursor_y, state.cursor_x)
    if _clear_collapsed_block(state):
        return
    if state.block_start is None:
        _set_transient_message(state, "Block end set — Ctrl-K B marks the start")
    else:
        _set_transient_message(state, "Block end set")


def _clear_collapsed_block(state: EditorState) -> bool:
    if state.block_start is None or state.block_end is None:
        return False
    if state.block_start != state.block_end:
        return False
    state.block_start = None
    state.block_end = None
    _set_transient_message(state, "Block cleared")
    return True


def _set_transient_message(
    state: EditorState, message: str, duration: float = 3.0
) -> None:
    state.transient_message = message
    state.transient_message_expires_at = time.monotonic() + duration


def _copy_block(state: EditorState, session: EditorSession | None) -> None:
    bounds = _block_bounds(state)
    if bounds is None:
        state.message = "Mark a block first"
        return
    start, end = bounds
    copied = copy.deepcopy(state.buffer.lines[start : end + 1])
    target = max(0, min(state.cursor_y, len(state.buffer.lines)))
    state.buffer.lines[target:target] = copied
    state.modified = True
    if session is not None:
        session.clipboard = copy.deepcopy(copied)
    _set_transient_message(state, f"Copied {len(copied)} line(s)")


def _move_block(state: EditorState, _session: EditorSession | None) -> None:
    bounds = _block_bounds(state)
    if bounds is None:
        state.message = "Mark a block first"
        return
    start, end = bounds
    selected = state.buffer.lines[start : end + 1]
    if any(line.read_only for line in selected):
        state.message = "Block contains read-only lines"
        return
    target = max(0, min(state.cursor_y, len(state.buffer.lines)))
    if start <= target <= end + 1:
        state.message = "Move target is inside the block"
        return
    moving = state.buffer.lines[start : end + 1]
    del state.buffer.lines[start : end + 1]
    if target > end:
        target -= len(moving)
    state.buffer.lines[target:target] = moving
    state.cursor_y = target
    state.modified = True
    state.message = f"Moved {len(moving)} lines"


def _replace_range(text: str, query: str, replacement: str, ignore_case: bool) -> tuple[str, int]:
    flags = re.IGNORECASE if ignore_case else 0
    return re.subn(re.escape(query), lambda _match: replacement, text, flags=flags)


def _matching_lines(state: EditorState, within_block: bool) -> tuple[int, int] | None:
    if within_block:
        bounds = _block_bounds(state)
        if bounds is None:
            state.message = "Mark a block first"
        return bounds
    if not state.buffer.lines:
        return None
    return 0, len(state.buffer.lines) - 1


def _find_next(
    state: EditorState,
    query: str,
    start_line: int,
    start_col: int,
    first_line: int,
    last_line: int,
    ignore_case: bool,
) -> tuple[int, int, int] | None:
    flags = re.IGNORECASE if ignore_case else 0
    pattern = re.compile(re.escape(query), flags)
    for line_index in range(max(first_line, start_line), last_line + 1):
        text = _visible_text(state.buffer.lines[line_index].text)
        col = start_col if line_index == start_line else 0
        match = pattern.search(text, col)
        if match:
            return line_index, match.start(), match.end()
    return None


def _find_previous(
    state: EditorState,
    query: str,
    first_line: int,
    last_line: int,
    ignore_case: bool,
) -> tuple[int, int, int] | None:
    flags = re.IGNORECASE if ignore_case else 0
    pattern = re.compile(re.escape(query), flags)
    for line_index in range(min(last_line, state.cursor_y), first_line - 1, -1):
        text = _visible_text(state.buffer.lines[line_index].text)
        stop = state.cursor_x if line_index == state.cursor_y else len(text)
        matches = list(pattern.finditer(text[:stop]))
        if matches:
            match = matches[-1]
            return line_index, match.start(), match.end()
    return None


def _replace_all(
    state: EditorState,
    query: str,
    replacement: str,
    first_line: int,
    last_line: int,
    ignore_case: bool,
) -> int:
    count = 0
    for line_index in range(first_line, last_line + 1):
        if state.buffer.lines[line_index].read_only:
            continue
        old = state.buffer.lines[line_index].text
        visible = _visible_text(old)
        changed, replacements = _replace_range(visible, query, replacement, ignore_case)
        if replacements:
            suffix = "{f6}" if old.endswith("{f6}") else ""
            state.buffer.lines[line_index].text = changed + suffix
            count += replacements
    if count:
        state.modified = True
    return count


def _replace_individual(
    state: EditorState,
    session: EditorSession | None,
    query: str,
    replacement: str,
    first_line: int,
    last_line: int,
    ignore_case: bool,
    backwards: bool,
) -> int:
    count = 0
    if backwards:
        matches: list[tuple[int, int, int]] = []
        flags = re.IGNORECASE if ignore_case else 0
        pattern = re.compile(re.escape(query), flags)
        for line_index in range(first_line, min(last_line, len(state.buffer.lines) - 1) + 1):
            if state.buffer.lines[line_index].read_only:
                continue
            text = _visible_text(state.buffer.lines[line_index].text)
            matches.extend((line_index, match.start(), match.end()) for match in pattern.finditer(text))
        matches = [match for match in matches if match[0] < state.cursor_y or match[1] < state.cursor_x]
        matches.reverse()
        for line_index, start, end in matches:
            state.cursor_y, state.cursor_x = line_index, start
            try:
                choice = _prompt_key(state, session, "Replace this match? (Y/n, Ctrl-C stops) ")
            except KeyboardInterrupt:
                break
            if _is_cancel(choice):
                break
            if (choice or "").lower() == "y":
                line = state.buffer.lines[line_index]
                visible = _visible_text(line.text)
                suffix = "{f6}" if line.text.endswith("{f6}") else ""
                line.text = visible[:start] + replacement + visible[end:] + suffix
                state.modified = True
                count += 1
        return count

    cursor_line, cursor_col = max(first_line, state.cursor_y), state.cursor_x
    while cursor_line <= min(last_line, len(state.buffer.lines) - 1):
        if state.buffer.lines[cursor_line].read_only:
            cursor_line += 1
            cursor_col = 0
            continue
        found = _find_next(
            state, query, cursor_line, cursor_col, first_line, last_line, ignore_case
        )
        if found is None:
            break
        line_index, start, end = found
        if state.buffer.lines[line_index].read_only:
            cursor_line, cursor_col = line_index, end
            continue
        state.cursor_y, state.cursor_x = line_index, start
        try:
            choice = _prompt_key(state, session, "Replace this match? (Y/n, Ctrl-C stops) ")
        except KeyboardInterrupt:
            break
        if _is_cancel(choice):
            break
        line = state.buffer.lines[line_index]
        visible = _visible_text(line.text)
        suffix = "{f6}" if line.text.endswith("{f6}") else ""
        if (choice or "").lower() == "y":
            line.text = visible[:start] + replacement + visible[end:] + suffix
            state.modified = True
            count += 1
            cursor_col = start + max(1, len(replacement))
        else:
            cursor_col = max(end, start + 1)
        cursor_line = line_index
        if cursor_col > len(_visible_text(state.buffer.lines[cursor_line].text)):
            cursor_line += 1
            cursor_col = 0
    return count


def _is_cancel(choice: str | None) -> bool:
    return choice in ("KEY_CTRL_C", "\x03")


def _find(state: EditorState, session: EditorSession | None) -> None:
    query = _prompt_text(state, session, "Find: ")
    if not query:
        state.message = "Find cancelled"
        return
    options = (_prompt_text(state, session, "Options: I=ignore case R=replace B=backwards K=block: ") or "").upper()
    ignore_case = "I" in options
    backwards = "B" in options
    bounds = _matching_lines(state, "K" in options)
    if bounds is None:
        return
    first_line, last_line = bounds
    state.last_search_query = query
    state.last_search_ignore_case = ignore_case
    state.last_search_within_block = "K" in options
    state.last_search_match = None
    state.last_search_anchor = None

    if "R" in options:
        replacement = _prompt_text(state, session, "Replace with: ")
        if replacement is None:
            state.message = "Replace cancelled"
            return
        mode = (_prompt_text(state, session, "Replace all or individual? (A/I) ") or "").upper()
        if mode.startswith("A"):
            count = _replace_all(state, query, replacement, first_line, last_line, ignore_case)
        elif mode.startswith("I"):
            count = _replace_individual(
                state, session, query, replacement, first_line, last_line, ignore_case, backwards
            )
        else:
            state.message = "Replace cancelled"
            return
        state.message = f"Replaced {count} match(es)"
        return

    found = (
        _find_previous(state, query, first_line, last_line, ignore_case)
        if backwards
        else _find_next(state, query, state.cursor_y, state.cursor_x, first_line, last_line, ignore_case)
    )
    if found is None:
        state.message = "No match"
        return
    state.cursor_y, state.cursor_x = found[0], found[1]
    state.last_search_match = found
    state.last_search_anchor = found
    state.message = "Match found"


def _next_match(state: EditorState, _session: EditorSession | None) -> None:
    query = state.last_search_query
    if not query:
        state.message = "No previous search"
        return

    previous = state.last_search_anchor
    state.last_search_match = None
    bounds = _matching_lines(state, state.last_search_within_block)
    if bounds is None:
        if not state.last_search_within_block and not state.buffer.lines:
            state.message = "No match"
        return

    first_line, last_line = bounds
    start_line, start_col = state.cursor_y, state.cursor_x
    if previous is not None and (state.cursor_y, state.cursor_x) == previous[:2]:
        # Advance one character from the previous start so overlapping literal
        # matches can be found without repeating the current one.
        start_line, start_col = previous[0], previous[1] + 1

    found = _find_next(
        state,
        query,
        start_line,
        start_col,
        first_line,
        last_line,
        state.last_search_ignore_case,
    )
    if found is None:
        state.message = "No match"
        return

    state.cursor_y, state.cursor_x = found[0], found[1]
    state.last_search_match = found
    state.last_search_anchor = found
    state.message = "Match found"


def _save(state: EditorState, session: EditorSession | None) -> None:
    _save_as_needed(state, session)


def _open(state: EditorState, session: EditorSession | None) -> None:
    target = _prompt_filename(state, session, "Edit file: ")
    if not target:
        state.message = "Open cancelled"
        return
    if not _confirm_dirty(state, session):
        state.message = "Open cancelled"
        return
    try:
        loaded = fileops.load_file(target)
    except FileNotFoundError:
        # An explicit open of a missing path starts a new, empty buffer at that
        # path; other load failures remain errors rather than becoming empties.
        loaded = EditorBuffer(lines=[], final_newline=True)
    except (OSError, UnicodeError, ValueError) as error:
        state.message = f"Could not open {target}: {error}"
        return
    state.filepath = str(target)
    state.buffer = loaded
    state.cursor_x = state.cursor_y = state.scroll_offset = state.scroll_x = 0
    state.last_search_match = None
    state.last_search_anchor = None
    state.undo_stack.clear()
    state.redo_stack.clear()
    state.block_start = state.block_end = None
    fileops.mark_clean(state)
    state.message = f"Opened {target}"


def _exit(state: EditorState, session: EditorSession | None) -> None:
    if session is None:
        if _confirm_dirty(state, session):
            state.cursor_y = -1
        return
    for window in session.windows:
        if not _confirm_dirty(window, session):
            return
    session.should_exit = True
    state.cursor_y = -1


def _close_window(state: EditorState, session: EditorSession | None) -> None:
    if session is None:
        _exit(state, session)
        return
    if not _confirm_dirty(state, session):
        state.message = "Close cancelled"
        return
    if len(session.windows) <= 1:
        session.should_exit = True
        state.cursor_y = -1
        return
    session.windows.pop(session.active_index)
    session.active_index = min(session.active_index, len(session.windows) - 1)


def _line_number(state: EditorState, session: EditorSession | None) -> None:
    value = _prompt_text(state, session, "Go to line: ")
    try:
        line_number = int(value or "")
    except ValueError:
        state.message = "Invalid line number"
        return
    if line_number < 1:
        state.message = "Line number must be positive"
        return
    if not state.buffer.lines:
        state.cursor_y = state.cursor_x = 0
        state.message = "Empty buffer"
        return
    state.cursor_y = max(0, min(len(state.buffer.lines) - 1, line_number - 1))
    state.cursor_x = min(state.cursor_x, len(_visible_text(state.buffer.lines[state.cursor_y].text)))
    state.message = f"Line {state.cursor_y + 1}"


def _next_window(state: EditorState, session: EditorSession | None) -> None:
    if session and len(session.windows) > 1:
        session.active_index = (session.active_index + 1) % len(session.windows)


def _previous_window(state: EditorState, session: EditorSession | None) -> None:
    if session and len(session.windows) > 1:
        session.active_index = (session.active_index - 1) % len(session.windows)


def _split_window(state: EditorState, session: EditorSession | None) -> None:
    if session is None:
        state.message = "Window splitting requires an editor session"
        return
    new_count = len(session.windows) + 1
    if session.screen_height and session.screen_height < new_count * 4:
        state.message = "Not enough screen height for another pane"
        return
    new_state = EditorState(
        width=state.width,
        height=state.height,
        test_mode=state.test_mode,
        buffer=EditorBuffer(lines=[BufferLine(text="")]),
    )
    fileops.mark_clean(new_state)
    session.windows.insert(session.active_index + 1, new_state)
    session.active_index += 1


def _wait_for_key(state: EditorState, session: EditorSession | None) -> None:
    if session is not None and session.test_mode:
        if session.input_func is not None:
            session.input_func()
        return
    if state.test_mode:
        return
    try:
        io.getch(timeout=None)
    except (KeyboardInterrupt, EOFError):
        return


def _help(state: EditorState, session: EditorSession | None) -> None:
    from .ui import show_help

    show_help()
    _wait_for_key(state, session)


def _notifications(state: EditorState, session: EditorSession | None) -> None:
    from .ui import show_notifications

    moniker = session.moniker if session else None
    show_notifications(moniker)
    if moniker:
        _wait_for_key(state, session)


def _register_defaults() -> None:
    bindings: dict[tuple[str, ...], Command] = {
        ("KEY_UP",): _move_up,
        ("KEY_DOWN",): _move_down,
        ("KEY_LEFT",): _move_left,
        ("KEY_RIGHT",): _move_right,
        ("KEY_HOME",): _home,
        ("KEY_END",): _end,
        ("KEY_CTRL_A",): _home,
        ("KEY_CTRL_E",): _end,
        ("KEY_PAGEUP",): _page_up,
        ("KEY_PAGEDOWN",): _page_down,
        ("KEY_BACKSPACE",): _backspace,
        ("KEY_DELETE",): _delete,
        ("KEY_ENTER",): _enter,
        ("KEY_TAB",): _insert_tab,
        ("KEY_INSERT",): _toggle_overwrite,
        ("KEY_CTRL_Z",): _undo,
        ("KEY_CTRL_UNDERSCORE",): _undo,
        ("KEY_CTRL_R",): _redo,
        ("KEY_CTRL_L",): _next_match,
        ("KEY_F1",): _help,
        ("KEY_F2",): _notifications,
        ("KEY_F3",): _toggle_render_mode,
        ("KEY_CTRL_K", "b"): _mark_block_start,
        ("KEY_CTRL_K", "k"): _mark_block_end,
        ("KEY_CTRL_K", "c"): _copy_block,
        ("KEY_CTRL_K", "m"): _move_block,
        ("KEY_CTRL_K", "x"): _exit,
        ("KEY_CTRL_K", "w"): _close_window,
        ("KEY_CTRL_K", "s"): _save,
        ("KEY_CTRL_K", "e"): _open,
        ("KEY_CTRL_K", "f"): _find,
        ("KEY_CTRL_K", "l"): _line_number,
        ("KEY_CTRL_K", "n"): _next_window,
        ("KEY_CTRL_K", "p"): _previous_window,
        ("KEY_CTRL_K", "o"): _split_window,
    }
    for sequence, callback in bindings.items():
        COMMANDS.setdefault(sequence, callback)


_register_defaults()

RENDER_PREVIEW_COMMANDS = {
    _move_up,
    _move_down,
    _move_left,
    _move_right,
    _home,
    _end,
    _page_up,
    _page_down,
    _toggle_render_mode,
    _help,
    _notifications,
    _exit,
    _close_window,
    _save,
    _open,
    _next_window,
    _previous_window,
    _split_window,
}
