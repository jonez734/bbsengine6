# keys.py
# Key registry and common handlers for the editor
# Uses inputstring.KEY_ACTIONS registry with wrapper functions

from __future__ import annotations

from bbsengine6 import io
from bbsengine6.io.inputstring import add_key_mapping, remove_key_mapping

from . import buffer, ui
from .state import EditorSession, EditorState

_editor_state_ref: EditorState | None = None
_registered_keys: list[str] = []


def set_editor_state(state: EditorState) -> None:
    global _editor_state_ref
    _editor_state_ref = state


def get_editor_state() -> EditorState | None:
    return _editor_state_ref


def handle_key(
    ch: str | None,
    state: EditorState,
    session: EditorSession | None = None,
) -> EditorState:
    global _editor_state_ref
    _editor_state_ref = state

    from .commands import _end_typing_group, _set_transient_message, dispatch_key

    if ch is None or len(ch) != 1 or not ch.isprintable():
        _end_typing_group(state)

    if dispatch_key(state, session, ch):
        _end_typing_group(state)
        return state

    if ch is None:
        return state

    if len(ch) == 1 and ch.isprintable():
        if session is not None and session.render_mode != "raw":
            _set_transient_message(state, f"{session.render_mode.title()} preview is read-only")
            return state
        from .commands import record_buffer_edit

        record_buffer_edit(
            state,
            lambda: buffer.insert_char(state, ch),
            group_typing=True,
        )

    return state


def _wrapper_f1(buffer: str, curpos: int, scroll_offset: int, max_width: int) -> tuple:
    ui.show_help()
    io.getch()
    return (buffer, curpos, scroll_offset)


def _wrapper_f2(buffer: str, curpos: int, scroll_offset: int, max_width: int) -> tuple:
    try:
        from bbsengine6.member import _threadlocal

        moniker = getattr(_threadlocal, "moniker", None)
    except (ImportError, AttributeError):
        moniker = None

    ui.show_notifications(moniker)
    io.getch()
    return (buffer, curpos, scroll_offset)


def _wrapper_ctrl_k(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> tuple:
    state = get_editor_state()
    if state:
        state.ctrl_k_mode = not state.ctrl_k_mode
    return (buffer, curpos, scroll_offset)


def register_common_handlers() -> None:
    handlers = [
        ("KEY_F1", _wrapper_f1),
        ("KEY_F2", _wrapper_f2),
        ("KEY_CTRL_K", _wrapper_ctrl_k),
    ]

    for key, handler in handlers:
        add_key_mapping(key, handler)
        _registered_keys.append(key)


def unregister_common_handlers() -> None:
    global _registered_keys

    for key in _registered_keys:
        remove_key_mapping(key)

    _registered_keys = []
