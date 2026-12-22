# state.py
# Editor state dataclasses

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable


class Justify(Enum):
    LEFT = auto()
    CENTER = auto()
    RIGHT = auto()


@dataclass
class BufferLine:
    text: str
    justify: Justify = Justify.LEFT
    read_only: bool = False
    soft_wrap: bool = True
    group_id: int | None = None


@dataclass
class EditorBuffer:
    lines: list[BufferLine] = field(default_factory=list)
    newline: str = "\n"
    final_newline: bool = True
    encoding: str = "utf-8"


@dataclass
class BufferSnapshot:
    lines: list[BufferLine]
    newline: str
    final_newline: bool
    cursor_x: int
    cursor_y: int


@dataclass
class EditorState:
    filepath: str | None = None
    buffer: EditorBuffer = field(default_factory=EditorBuffer)
    cursor_x: int = 0
    cursor_y: int = 0
    scroll_offset: int = 0
    modified: bool = False
    ctrl_k_mode: bool = False
    pending_keys: tuple[str, ...] = ()
    width: int = 0
    height: int = 0
    test_mode: bool = False
    overwrite_mode: bool = False
    scroll_x: int = 0
    preview_scroll_offset: int = 0
    preview_line_count: int = 0
    block_start: tuple[int, int] | None = None
    block_end: tuple[int, int] | None = None
    clean_snapshot: BufferSnapshot | None = None
    undo_stack: list[BufferSnapshot] = field(default_factory=list)
    redo_stack: list[BufferSnapshot] = field(default_factory=list)
    last_typing_at: float | None = None
    last_search_query: str | None = None
    last_search_ignore_case: bool = False
    last_search_within_block: bool = False
    last_search_match: tuple[int, int, int] | None = None
    last_search_anchor: tuple[int, int, int] | None = None
    message: str = ""
    transient_message: str = ""
    transient_message_expires_at: float | None = None


def create_editor_state(
    filepath: str | None = None,
    width: int = 0,
    height: int = 0,
    test_mode: bool = False,
) -> EditorState:
    state = EditorState(
        filepath=filepath,
        buffer=EditorBuffer(),
        cursor_x=0,
        cursor_y=0,
        scroll_offset=0,
        modified=False,
        ctrl_k_mode=False,
        pending_keys=(),
        width=width,
        height=height,
        test_mode=test_mode,
    )
    state.clean_snapshot = BufferSnapshot(
        lines=[], newline=state.buffer.newline, final_newline=state.buffer.final_newline,
        cursor_x=0, cursor_y=0,
    )
    return state


@dataclass
class EditorSession:
    """An editor run, containing one or more independently editable windows."""

    windows: list[EditorState]
    input_func: Callable[[], str | None] | None = None
    args: object | None = None
    moniker: str | None = None
    test_mode: bool = False
    screen_width: int = 0
    screen_height: int = 0
    active_index: int = 0
    render_mode: str = "raw"
    clipboard: list[BufferLine] = field(default_factory=list)
    should_exit: bool = False

    @property
    def active(self) -> EditorState:
        if not self.windows:
            self.windows.append(create_editor_state(test_mode=self.test_mode))
            self.active_index = 0
        self.active_index = max(0, min(self.active_index, len(self.windows) - 1))
        return self.windows[self.active_index]
