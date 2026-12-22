# ui.py
# Shared UI functions for the editor

from __future__ import annotations

import time

from bbsengine6 import bottombar, io

from .state import EditorSession, EditorState

# Per-editor fragment tracking. unregister_bottombar() unregisters only
# the fragments this module registered so casino / empyre / etc. bottombar
# state is not clobbered on editor exit.
_editor_fragments: list = []


def init_screen() -> None:
    """Set up the bottom bar for an editor. bottombar.init() is once per process, so this is safe to repeat."""
    bottombar.init()


def show_help() -> None:
    io.echo("{cls}", end="", wordwrap=False, flush=True)
    io.echo("{bold}Editor Help{/bold}")
    io.echo("")
    io.echo("Arrow keys     : Navigate without editing text")
    io.echo("Home/End       : Jump to line start/end")
    io.echo("Page Up/Down   : Scroll editor")
    io.echo("Enter          : Split line (hard return)")
    io.echo("Backspace      : Delete before cursor / join previous line")
    io.echo("Delete         : Delete at cursor / join next line")
    io.echo("Insert         : Toggle insert/overwrite mode")
    io.echo("Ctrl+_ / Ctrl+Z: Undo; Ctrl+R: redo")
    io.echo("Ctrl+L         : Find next match (inverse highlight)")
    io.echo("F3             : Cycle Raw / Markdown / Echo preview")
    io.echo("F1             : This help")
    io.echo("F2             : View messages")
    io.echo("Ctrl+K x       : Save and exit")
    io.echo("Ctrl+K w       : Close current window")
    io.echo("Ctrl+K s/e/f   : Save / open / find")
    io.echo("Ctrl+K n/p/o   : Next / previous / split window")
    io.echo("")
    io.echo("Press any key to continue...", end="", flush=True)


def show_notifications(moniker: str | None) -> None:
    if not moniker:
        return

    io.echo("{cls}", end="", wordwrap=False, flush=True)
    try:
        from bbsengine6.io.getch import _show_pending_notifications

        _show_pending_notifications(moniker)
    except Exception:  # noqa: BLE001 - notifications must not break editing
        io.echo("Notifications unavailable.")
        io.echo("Press any key to continue...")


def exit_prompt(state: EditorState, **kwargs) -> bool:
    if state.test_mode or not state.modified:
        return True

    io.echo("File modified. Save? (Y/n/c): ", end="", flush=True)
    ch = io.getch()
    io.echo("")

    if ch is None:
        return False

    ch_upper = ch.upper() if ch else ""

    if ch_upper == "Y":
        from . import fileops

        return bool(fileops.save_file(state))
    elif ch_upper == "N":
        return True
    elif ch_upper == "C":
        return False

    return False


def editor_status_fragment(**kwargs) -> str:
    session: EditorSession | None = kwargs.get("session")
    state: EditorState | None = kwargs.get("state")
    if session is not None:
        state = session.active
    if state is None:
        return "Editor"
    if session is not None:
        if session.render_mode == "raw":
            return f"F3:Markdown | {state.cursor_y + 1}:{state.cursor_x + 1}"
        if session.render_mode == "markdown":
            return f"F3:Echo | MD preview {state.preview_scroll_offset + 1}"
        return f"F3:Raw | Echo preview {state.preview_scroll_offset + 1}"
    return f"{state.cursor_y + 1}:{state.cursor_x + 1}"


def status_left(state: EditorState, width: int | None = None) -> str:
    if state.transient_message:
        expires_at = state.transient_message_expires_at
        if expires_at is not None and time.monotonic() >= expires_at:
            state.transient_message = ""
            state.transient_message_expires_at = None
        else:
            mode = "O" if state.overwrite_mode else "I"
            modified = " *" if state.modified else ""
            parts = f"{mode}{modified} | {state.transient_message}"
            return parts[:width] if width else parts

    name = state.filepath if state.filepath else "(new file)"
    basename = name.rsplit("/", 1)[-1]
    extension = basename.rsplit(".", 1)
    suffix = extension[-1].lower() if len(extension) > 1 else basename.lower()
    syntax = {
        "md": "Markdown",
        "markdown": "Markdown",
        "py": "Python",
        "php": "PHP",
        "js": "JavaScript",
        "json": "JSON",
        "toml": "TOML",
        "c": "C",
        "h": "C",
        "makefile": "Makefile",
    }.get(suffix, "Text")
    mode = "O" if state.overwrite_mode else "I"
    modified = " *" if state.modified else ""
    prefix = f"{mode} "
    suffix = f"{modified} ({syntax})"
    message = f" | {state.message}" if state.message else ""
    if width and len(prefix) + len(name) + len(suffix) + len(message) > width:
        name_width = max(1, width - len(prefix) - len(suffix) - len(message))
        if name_width <= 3:
            name = name[:name_width]
        else:
            name = "..." + name[-(name_width - 3) :]
    parts = prefix + name + suffix + message
    if width and len(parts) > width:
        message_width = max(0, width - len(prefix) - len(name) - len(suffix))
        message = message[:message_width]
        parts = prefix + name + suffix + message
    if width and len(parts) > width:
        parts = parts[:width]
    return parts


def register_bottombar(state: EditorState | EditorSession, **kwargs) -> None:
    def fragment(**kwargs) -> str:
        return editor_status_fragment(
            session=state if isinstance(state, EditorSession) else None,
            state=state if isinstance(state, EditorState) else None,
        )

    bottombar.register_bottombar_fragment(fragment)
    _editor_fragments.append(fragment)


def unregister_bottombar() -> None:
    global _editor_fragments
    for fn in _editor_fragments:
        bottombar.unregister_bottombar_fragment(fn)
    _editor_fragments = []
