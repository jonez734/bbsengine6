# ed/__init__.py
# Terminal-based visual editor package

from __future__ import annotations

from typing import Callable

from .common import (
    BufferLine,
    EditorBuffer,
    EditorSession,
    EditorState,
    Justify,
    create_editor_state,
    exit_prompt,
    get_content,
    handle_key,
    init_screen,
    load_file,
    register_bottombar,
    save_file,
    set_editor_state,
    show_help,
    show_notifications,
    unregister_bottombar,
    unregister_common_handlers,
)


def run(
    args,
    moniker,
    mode: str = "visual",
    filepath: str | None = None,
    input_func: Callable[[], str | None] | None = None,
    test_mode: bool = False,
    standalone: bool = False,
) -> str | None:
    if mode == "visual":
        from .visual import run as visual_run

        return visual_run(args, moniker, filepath, input_func, test_mode, standalone)
    elif mode == "line":
        from .line import run as line_run

        return line_run(args, moniker, filepath, input_func, test_mode, standalone)
    else:
        raise ValueError(f"Unknown editor mode: {mode}")


def init(args, **kwargs) -> bool:
    return True


def access(args, op, **kwargs) -> bool:
    return True


def buildargs(args, **kwargs) -> None:
    return None


def help(**kw) -> None:
    show_help()


def main(args, **kw) -> bool:
    kind = kw.get("kind", "visual")
    filepath = kw.get("filepath")
    moniker = kw.get("moniker")

    result = run(args, moniker, mode=kind, filepath=filepath)
    return result is not None


__all__ = [
    "BufferLine",
    "EditorBuffer",
    "EditorSession",
    "EditorState",
    "Justify",
    "access",
    "buildargs",
    "create_editor_state",
    "exit_prompt",
    "get_content",
    "handle_key",
    "help",
    "init",
    "init_screen",
    "load_file",
    "main",
    "register_bottombar",
    "run",
    "save_file",
    "set_editor_state",
    "show_help",
    "show_notifications",
    "unregister_bottombar",
    "unregister_common_handlers",
]
