# visual/__init__.py
# Visual editor mode

from __future__ import annotations

from typing import Callable

from ..common import (
    BufferLine,
    EditorSession,
    create_editor_state,
    get_content,
    handle_key,
    init_screen,
    load_file,
    mark_clean,
    register_bottombar,
    set_editor_state,
    unregister_bottombar,
)
from . import render


def run(
    args,
    moniker,
    filepath: str | None = None,
    input_func: Callable[[], str | None] | None = None,
    test_mode: bool = False,
) -> str | None:
    if not test_mode:
        init_screen()
    # Editor-local key dispatch avoids altering the process-wide inputstring
    # mapping table. The IO layer already supports finite getch timeouts.
    from bbsengine6.io import terminal

    width = 80 if test_mode else terminal.width()
    height = 24 if test_mode else terminal.lines()

    state = create_editor_state(filepath=filepath, width=width, height=height, test_mode=test_mode)

    if filepath:
        try:
            state.buffer = load_file(filepath)
            mark_clean(state)
        except (OSError, UnicodeError, ValueError) as error:
            state.filepath = None
            state.message = f"Could not open {filepath}: {error}"

    if len(state.buffer.lines) == 0:
        state.buffer.lines.append(BufferLine(text=""))
        mark_clean(state)

    session = EditorSession(
        windows=[state],
        input_func=input_func,
        args=args,
        moniker=moniker,
        test_mode=test_mode,
        screen_width=width,
        screen_height=height,
    )

    if not test_mode:
        register_bottombar(session)

    try:
        from bbsengine6 import io

        def get_input(timeout: float | None = None) -> str | None:
            if input_func is not None:
                return input_func()
            return io.getch(timeout=timeout)

        while True:
            try:
                state = session.active
                if not test_mode:
                    session.screen_width = terminal.width()
                    session.screen_height = terminal.lines()
                    render.render_session(session, args=args)

                set_editor_state(state)

                ch = get_input(timeout=0.8 if state.pending_keys else 2.0)

                if ch is None:
                    if state.pending_keys:
                        handle_key(None, state, session)
                    if input_func is None:
                        continue
                    break

                state = handle_key(ch, state, session)

                if session.should_exit or state.cursor_y < 0:
                    break
            except (KeyboardInterrupt, EOFError):
                state.cursor_y = -1
                break
    finally:
        if not test_mode:
            io.echo("{clear}", end="", flush=True)
            unregister_bottombar()
        # Kept for API compatibility with line-editor users. The visual
        # editor itself does not register global inputstring key callbacks.

    return get_content(session.active)
