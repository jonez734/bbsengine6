# buffer.py
# Buffer manipulation functions for the editor

from __future__ import annotations

import unicodedata

from .state import BufferLine, EditorState


def get_line(state: EditorState, **kwargs) -> BufferLine | None:
    if 0 <= state.cursor_y < len(state.buffer.lines):
        return state.buffer.lines[state.cursor_y]
    return None


def get_line_text(state: EditorState, **kwargs) -> str:
    line = get_line(state)
    if line is None:
        return ""
    return line.text


def ensure_line_exists(state: EditorState, **kwargs) -> EditorState:
    if state.cursor_y >= len(state.buffer.lines):
        state.buffer.lines.append(BufferLine(text=""))
    return state


def insert_char(state: EditorState, char: str, **kwargs) -> EditorState:
    if state.cursor_y >= len(state.buffer.lines):
        state = ensure_line_exists(state)

    line = state.buffer.lines[state.cursor_y]
    if line.read_only:
        return state

    has_hard_return = line.text.endswith("{f6}")
    text = _without_hard_return(line.text)
    state.cursor_x = max(0, min(state.cursor_x, len(text)))
    before = text[: state.cursor_x]
    original = line.text
    if state.overwrite_mode and state.cursor_x < len(text):
        after = text[state.cursor_x + 1 :]
        line.text = before + char + after
    else:
        after = text[state.cursor_x :]
        line.text = before + char + after
    if has_hard_return:
        line.text += "{f6}"
    state.cursor_x += 1
    if line.text != original:
        state.modified = True

    if line.soft_wrap:
        state = recalculate_wrap(state, state.cursor_y)

    if _cursor_cell(state) >= _wrap_width(state, line):
        state = wrap_line(state)

    return state


def delete_char(state: EditorState, **kwargs) -> EditorState:
    if state.cursor_y >= len(state.buffer.lines):
        return state

    line = state.buffer.lines[state.cursor_y]
    if line.read_only:
        return state

    has_hard_return = line.text.endswith("{f6}")
    text = _without_hard_return(line.text)
    if state.cursor_x < len(text):
        before = text[: state.cursor_x]
        after = text[state.cursor_x + 1 :]
        line.text = before + after + ("{f6}" if has_hard_return else "")
        state.modified = True

        if line.soft_wrap:
            state = recalculate_wrap(state, state.cursor_y)
    elif state.cursor_y + 1 < len(state.buffer.lines):
        next_line = state.buffer.lines[state.cursor_y + 1]
        if next_line.read_only:
            return state
        line.text = _without_hard_return(line.text) + next_line.text
        state.buffer.lines.pop(state.cursor_y + 1)
        state.modified = True

    return state


def backspace(state: EditorState, **kwargs) -> EditorState:
    if state.cursor_y >= len(state.buffer.lines):
        return state

    line = state.buffer.lines[state.cursor_y]
    if line.read_only:
        return state

    if state.cursor_x == 0:
        if state.cursor_y > 0:
            state = unwrap_line(state)
        return state

    has_hard_return = line.text.endswith("{f6}")
    text = _without_hard_return(line.text)
    state.cursor_x = min(state.cursor_x, len(text))
    before = text[: state.cursor_x - 1]
    after = text[state.cursor_x :]
    line.text = before + after + ("{f6}" if has_hard_return else "")
    state.cursor_x -= 1
    state.modified = True

    if line.soft_wrap:
        state = recalculate_wrap(state, state.cursor_y)

    return state


def wrap_line(state: EditorState, **kwargs) -> EditorState:
    if state.cursor_y >= len(state.buffer.lines):
        return state

    line = state.buffer.lines[state.cursor_y]
    if line.read_only:
        return state

    has_hard_return = line.text.endswith("{f6}")
    text = _without_hard_return(line.text)
    if len(text) == 0:
        return state

    width = _wrap_width(state, line)

    last_space = -1
    cell = 0
    for i, char in enumerate(text):
        if char == " " and cell < width:
            last_space = i
        cell += _char_width(char, cell)
        if cell >= width:
            break

    if last_space == -1:
        return state

    before = text[:last_space]
    after = text[last_space + 1 :]
    if has_hard_return:
        after += "{f6}"

    line.text = before

    group_id = line.group_id
    if group_id is None:
        group_id = state.cursor_y + 1

    new_line = BufferLine(
        text=after,
        justify=line.justify,
        read_only=False,
        soft_wrap=True,
        group_id=group_id,
    )

    state.buffer.lines.insert(state.cursor_y + 1, new_line)
    if state.cursor_x > last_space:
        state.cursor_y += 1
        state.cursor_x = min(len(_without_hard_return(after)), state.cursor_x - last_space - 1)
        state.scroll_x = 0
    else:
        state.cursor_x = min(state.cursor_x, len(before))
    state.modified = True

    return state


def unwrap_line(state: EditorState, **kwargs) -> EditorState:
    if state.cursor_y == 0:
        return state

    current_line = state.buffer.lines[state.cursor_y]
    prev_line = state.buffer.lines[state.cursor_y - 1]

    if current_line.read_only or prev_line.read_only:
        return state

    prev_line.text = _without_hard_return(prev_line.text) + current_line.text
    state.buffer.lines.pop(state.cursor_y)

    state.cursor_y -= 1
    state.cursor_x = len(prev_line.text)
    state.modified = True

    state = recalculate_wrap(state, state.cursor_y)

    return state


def split_line(state: EditorState, **kwargs) -> EditorState:
    if state.cursor_y >= len(state.buffer.lines):
        state = ensure_line_exists(state)

    line = state.buffer.lines[state.cursor_y]
    if line.read_only:
        return state

    text = _without_hard_return(line.text)
    before = text[: state.cursor_x] + "{f6}"
    after = text[state.cursor_x :]

    line.text = before

    group_id = line.group_id
    if group_id is None:
        group_id = state.cursor_y + 1

    new_line = BufferLine(
        text=after,
        justify=line.justify,
        read_only=False,
        soft_wrap=False,
        group_id=group_id,
    )

    state.buffer.lines.insert(state.cursor_y + 1, new_line)
    state.cursor_x = 0
    state.cursor_y += 1
    state.modified = True

    return state


def recalculate_wrap(state: EditorState, line_index: int, **kwargs) -> EditorState:
    if line_index >= len(state.buffer.lines):
        return state

    line = state.buffer.lines[line_index]
    if not line.soft_wrap:
        return state

    group_id = line.group_id
    if group_id is None:
        group_id = line_index + 1

    width = state.width - 4
    if width <= 0:
        width = 80

    end_idx = line_index + 1
    while end_idx < len(state.buffer.lines):
        next_line = state.buffer.lines[end_idx]
        if next_line.group_id != group_id or not next_line.soft_wrap:
            break
        end_idx += 1

    return state


def _without_hard_return(text: str) -> str:
    return text.removesuffix("{f6}")


def _char_width(char: str, column: int) -> int:
    if char == "\t":
        return 8 - column % 8
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def _display_width(text: str) -> int:
    column = 0
    for char in text:
        column += _char_width(char, column)
    return column


def _wrap_width(state: EditorState, line: BufferLine | None = None) -> int:
    """Text cells available before the rendered row reaches terminal width."""
    if state.width <= 0:
        return 80
    if line is None:
        line = get_line(state)
    if line is not None and line.soft_wrap and line.group_id is not None:
        prefix_width = len(str(line.group_id)) + 3
    else:
        prefix_width = max(3, len(str(max(1, len(state.buffer.lines)))) + 2)
    terminal_width = state.width
    return max(1, terminal_width - prefix_width)


def _cursor_cell(state: EditorState) -> int:
    line = get_line(state)
    if line is None:
        return 0
    text = _without_hard_return(line.text)
    return _display_width(text[: state.cursor_x])
