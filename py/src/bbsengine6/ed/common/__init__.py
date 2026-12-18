# common/__init__.py
# Shared code for all editor modes

from .buffer import (
    backspace,
    delete_char,
    ensure_line_exists,
    get_line,
    get_line_text,
    insert_char,
    recalculate_wrap,
    split_line,
    unwrap_line,
    wrap_line,
)
from .fileops import get_content, load_file, mark_clean, save_file
from .keys import (
    get_editor_state,
    handle_key,
    register_common_handlers,
    set_editor_state,
    unregister_common_handlers,
)
from .state import (
    BufferLine,
    EditorBuffer,
    EditorSession,
    EditorState,
    Justify,
    create_editor_state,
)
from .ui import (
    exit_prompt,
    init_screen,
    register_bottombar,
    show_help,
    show_notifications,
    unregister_bottombar,
)

__all__ = [
    "BufferLine",
    "EditorBuffer",
    "EditorSession",
    "EditorState",
    "Justify",
    "backspace",
    "create_editor_state",
    "delete_char",
    "ensure_line_exists",
    "exit_prompt",
    "get_content",
    "get_editor_state",
    "get_line",
    "get_line_text",
    "handle_key",
    "init_screen",
    "insert_char",
    "load_file",
    "mark_clean",
    "recalculate_wrap",
    "register_bottombar",
    "register_common_handlers",
    "save_file",
    "set_editor_state",
    "show_help",
    "show_notifications",
    "split_line",
    "unregister_bottombar",
    "unregister_common_handlers",
    "unwrap_line",
    "wrap_line",
]
