# visual/render.py
# Visual editor rendering

from __future__ import annotations

from bbsengine6 import bottombar, io
from bbsengine6.io import terminal

from ..common import EditorSession, EditorState, Justify
from ..common.fileops import get_content
from ..common.ui import status_left


def render_line(line_num: int, group_id: int | None, soft_wrap: bool, text: str) -> str:
    if soft_wrap and group_id is not None:
        continuation = chr(ord("a") + (line_num - group_id))
        prefix = f"{group_id}{continuation}: "
    else:
        prefix = f"{line_num + 1}: "

    return prefix + text


def apply_justify(text: str, justify: Justify, width: int) -> str:
    text = text.replace("{f6}", "")
    padding = max(0, width - terminal.display_width(text))

    if justify == Justify.CENTER:
        left_padding = padding // 2
        return (" " * left_padding) + text + (" " * (padding - left_padding))
    elif justify == Justify.RIGHT:
        return (" " * padding) + text
    else:
        return text + (" " * padding)


def render(state: EditorState, **kwargs) -> None:
    """Render a single editor state (compatibility API)."""
    render_session(
        EditorSession(windows=[state], args=kwargs.get("args"), test_mode=state.test_mode),
        **kwargs,
    )


# Backwards-compatible private names; new code uses the shared io helpers.
_char_width = terminal.char_width
_display_width = terminal.display_width
_expand_tabs = terminal.expand_tabs
_slice_cells = terminal.slice_cells


def _line_prefix(line_num: int, group_id: int | None, soft_wrap: bool) -> str:
    if soft_wrap and group_id is not None:
        continuation = chr(ord("a") + max(0, line_num - group_id))
        return f"{group_id}{continuation}: "
    return f"{line_num + 1}: "


def _ensure_visible(state: EditorState, pane_height: int, width: int) -> tuple[int, int]:
    if state.buffer.lines:
        state.cursor_y = max(0, min(state.cursor_y, len(state.buffer.lines) - 1))
        line = state.buffer.lines[state.cursor_y].text
        line = line.removesuffix("{f6}")
        state.cursor_x = max(0, min(state.cursor_x, len(line)))
    else:
        state.cursor_x = state.cursor_y = 0

    pane_height = max(1, pane_height)
    if state.cursor_y < state.scroll_offset:
        state.scroll_offset = state.cursor_y
    elif state.cursor_y >= state.scroll_offset + pane_height:
        state.scroll_offset = state.cursor_y - pane_height + 1
    max_scroll = max(0, len(state.buffer.lines) - pane_height)
    state.scroll_offset = max(0, min(state.scroll_offset, max_scroll))

    prefix_width = max(3, len(str(max(1, len(state.buffer.lines)))) + 2)
    content_width = max(1, width - prefix_width)
    line = state.buffer.lines[state.cursor_y].text if state.buffer.lines else ""
    line = line.removesuffix("{f6}")
    expanded_line = terminal.expand_tabs(line)
    expanded_before = terminal.expand_tabs(line[: state.cursor_x])
    cursor_cell = terminal.display_width(expanded_before)
    if terminal.display_width(expanded_line) <= content_width:
        state.scroll_x = 0
    elif cursor_cell < state.scroll_x:
        state.scroll_x = cursor_cell
    elif cursor_cell >= state.scroll_x + content_width:
        state.scroll_x = cursor_cell - content_width + 1
    state.scroll_x = max(0, state.scroll_x)
    return prefix_width, cursor_cell


def _highlighted_row_parts(
    state: EditorState,
    line_index: int,
    text: str,
    shown_prefix: str,
    shown_text: str,
    prefix_width: int,
    content_width: int,
    width: int,
    justify_padding: int,
) -> tuple[str, str, str] | None:
    """Split a rendered source row around the visible part of its search match."""
    match = state.last_search_match
    if match is None or match[0] != line_index or prefix_width >= width:
        return None

    _, match_start, match_end = match
    if not 0 <= match_start < match_end <= len(text):
        return None

    start_cell = terminal.display_width(terminal.expand_tabs(text[:match_start]))
    end_cell = terminal.display_width(terminal.expand_tabs(text[:match_end]))
    start_cell += justify_padding - state.scroll_x
    end_cell += justify_padding - state.scroll_x
    visible_start = max(0, start_cell)
    visible_end = min(content_width, end_cell)
    if visible_start >= visible_end:
        return None

    before = terminal.slice_cells(shown_text, 0, visible_start)
    highlighted = terminal.slice_cells(
        shown_text, visible_start, visible_end - visible_start
    )
    after = terminal.slice_cells(
        shown_text, visible_end, content_width - visible_end
    )
    return shown_prefix + before, highlighted, after


def render_session(session: EditorSession, **kwargs) -> None:
    """Render one or more stacked panes and the active-pane status bar."""
    io.echo("{cls}", end="", wordwrap=False, flush=False)
    if not session.windows:
        return

    active = session.active
    width = max(1, session.screen_width or active.width)
    total_height = max(1, session.screen_height or active.height)
    markdown_preview = session.render_mode == "markdown"
    echo_preview = session.render_mode == "echo"
    render_preview = markdown_preview or echo_preview
    preview_lines_by_window: list[list] = []
    if markdown_preview:
        from bbsengine6.io.markdown import markdown_to_echo_lines

        preview_lines_by_window = [
            markdown_to_echo_lines(get_content(state), width=width)
            for state in session.windows
        ]
    pane_count = len(session.windows)
    visible_windows = list(enumerate(session.windows))
    if total_height <= 1:
        visible_windows = []
    elif total_height < 2 * pane_count:
        # Preserve the active pane and the status row rather than letting
        # dividers/panes overwrite the bottom bar on a very short terminal.
        visible_windows = [(session.active_index, active)]
    rendered_count = len(visible_windows)
    available_rows = max(0, total_height - 1 - max(0, rendered_count - 1))
    if rendered_count and available_rows < rendered_count:
        visible_windows = [(session.active_index, active)]
        rendered_count = 1
        available_rows = max(0, total_height - 1)
    base_height, extra = divmod(available_rows, rendered_count) if rendered_count else (0, 0)
    screen_row = 1
    active_cursor = (1, 1)

    for pane_index, (window_index, state) in enumerate(visible_windows):
        pane_height = max(1, base_height + (1 if pane_index < extra else 0))
        state.width = width
        state.height = pane_height
        if render_preview:
            if markdown_preview:
                preview_lines = preview_lines_by_window[window_index]
                state.preview_line_count = len(preview_lines)
            else:
                preview_lines = None
                state.preview_line_count = len(state.buffer.lines)
            state.preview_scroll_offset = max(
                0,
                min(
                    state.preview_scroll_offset,
                    max(0, state.preview_line_count - pane_height),
                ),
            )
            prefix_width, cursor_cell = 0, 0
            content_width = width
        else:
            prefix_width, cursor_cell = _ensure_visible(state, pane_height, width)
            content_width = max(1, width - prefix_width)
        for row_offset in range(pane_height):
            line_index = (
                state.preview_scroll_offset + row_offset
                if render_preview
                else state.scroll_offset + row_offset
            )
            highlighted_parts = None
            if markdown_preview and line_index < len(preview_lines):
                preview_line = preview_lines[line_index]
                row_text = preview_line.markup + " " * max(
                    0, width - preview_line.cells
                )
            elif echo_preview and line_index < len(state.buffer.lines):
                line = state.buffer.lines[line_index]
                prefix = _line_prefix(line_index, line.group_id, line.soft_wrap)
                display_line = prefix + terminal.expand_tabs(
                    line.text.removesuffix("{f6}")
                )
                row_text = terminal.slice_cells(display_line, 0, width) + "{/all}"
            elif not render_preview and line_index < len(state.buffer.lines):
                line = state.buffer.lines[line_index]
                text = line.text.removesuffix("{f6}")
                prefix = _line_prefix(line_index, line.group_id, line.soft_wrap)
                shown_prefix = terminal.slice_cells(prefix, 0, prefix_width)
                expanded_text = terminal.expand_tabs(text)
                justify_padding = 0
                if (
                    line.justify != Justify.LEFT
                    and state.scroll_x == 0
                    and terminal.display_width(expanded_text) <= content_width
                ):
                    padding = content_width - terminal.display_width(expanded_text)
                    if line.justify == Justify.CENTER:
                        justify_padding = padding // 2
                    else:
                        justify_padding = padding
                    shown_text = apply_justify(expanded_text, line.justify, content_width)
                else:
                    shown_text = terminal.slice_cells(
                        expanded_text, state.scroll_x, content_width
                    )
                display_line = shown_prefix + shown_text
                row_text = terminal.slice_cells(display_line, 0, width)
                highlighted_parts = _highlighted_row_parts(
                    state,
                    line_index,
                    text,
                    shown_prefix,
                    shown_text,
                    prefix_width,
                    content_width,
                    width,
                    justify_padding,
                )
            else:
                row_text = " " * width
                highlighted_parts = None
            screen_line = screen_row + row_offset
            io.echo(
                f"{{curpos:{screen_line},1}}",
                end="",
                wordwrap=False,
                flush=False,
            )
            if highlighted_parts is None:
                io.echo(
                    row_text,
                    end="",
                    wordwrap=False,
                    flush=False,
                    emoji=not markdown_preview,
                    literal=not render_preview,
                    style_only=echo_preview,
                )
            else:
                before, highlighted, after = highlighted_parts
                for segment, literal in (
                    (before, True),
                    ("{inverse}", False),
                    (highlighted, True),
                    ("{/inverse}", False),
                    (after, True),
                ):
                    if segment:
                        io.echo(
                            segment,
                            end="",
                            wordwrap=False,
                            flush=False,
                            emoji=True,
                            literal=literal,
                        )

        if window_index == session.active_index:
            if render_preview:
                active_cursor = (screen_row, 1)
            else:
                line = state.buffer.lines[state.cursor_y].text if state.buffer.lines else ""
                line = line.removesuffix("{f6}")
                prefix = _line_prefix(
                    state.cursor_y,
                    state.buffer.lines[state.cursor_y].group_id if state.buffer.lines else None,
                    state.buffer.lines[state.cursor_y].soft_wrap if state.buffer.lines else False,
                )
                cursor_col = len(prefix) + cursor_cell - state.scroll_x + 1
                active_cursor = (screen_row + state.cursor_y - state.scroll_offset, cursor_col)

        screen_row += pane_height
        if pane_index < rendered_count - 1:
            io.echo(
                f"{{curpos:{screen_row},1}}",
                end="",
                wordwrap=False,
                flush=False,
            )
            io.echo(("-" * width)[:width], end="", wordwrap=False, flush=False)
            screen_row += 1

    cursor_y, cursor_x = active_cursor
    if total_height > 1:
        cursor_y = max(1, min(total_height - 1, cursor_y))
        cursor_x = max(1, min(width, cursor_x))
        io.echo(
            f"{{curpos:{cursor_y},{cursor_x}}}",
            end="",
            wordwrap=False,
            flush=True,
        )

    mode_label = {
        "raw": "[RAW] ",
        "markdown": "[MD PREVIEW] ",
        "echo": "[ECHO PREVIEW] ",
    }[session.render_mode]
    left = mode_label + status_left(
        active, width=max(1, width - 12 - len(mode_label))
    )
    if pane_count > 1:
        pane_label = f"[{session.active_index + 1}/{pane_count}] "
        left = pane_label + mode_label + status_left(
            active,
            width=max(1, width - 12 - len(pane_label) - len(mode_label)),
        )
    bottombar.setbottombar(
        kwargs.get("args", session.args), left, state=active, session=session
    )
