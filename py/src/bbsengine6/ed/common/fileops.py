# fileops.py
# File I/O operations for the editor

import os
import stat
import tempfile
from pathlib import Path

from .state import BufferLine, BufferSnapshot, EditorBuffer, EditorState

MAX_FILE_SIZE = 1024 * 1024


class FileTooLargeError(ValueError):
    """Raised when a file exceeds the editor's 1 MiB limit."""


def load_file(filepath: str, *, max_size: int = MAX_FILE_SIZE) -> EditorBuffer:
    """Load a UTF-8 text file without losing newline or EOF-newline details."""
    path = Path(filepath)
    size = path.stat().st_size
    if size > max_size:
        raise FileTooLargeError(f"File is larger than {max_size} bytes")

    # Read at most one byte past the limit in case the file grows after stat().
    with path.open("rb") as stream:
        data = stream.read(max_size + 1)
    if len(data) > max_size:
        raise FileTooLargeError(f"File is larger than {max_size} bytes")

    text = data.decode("utf-8", errors="strict")
    if "\r\n" in text:
        newline = "\r\n"
    elif "\r" in text:
        newline = "\r"
    else:
        newline = "\n"

    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    final_newline = normalized.endswith("\n")
    if normalized == "":
        raw_lines: list[str] = []
    else:
        raw_lines = normalized.split("\n")
        if final_newline:
            raw_lines.pop()

    return EditorBuffer(
        lines=[BufferLine(text=line, soft_wrap=False) for line in raw_lines],
        newline=newline,
        final_newline=final_newline,
        encoding="utf-8",
    )


def save_file(state: EditorState, **kwargs) -> bool:
    if state.filepath is None:
        return False

    path = Path(state.filepath)
    temporary_path: str | None = None
    try:
        # Replace the symlink's target, not the symlink directory entry.
        path = path.resolve(strict=False)
        content = state.buffer.newline.join(_line_text(line) for line in state.buffer.lines)
        if state.buffer.final_newline and state.buffer.lines:
            content += state.buffer.newline
        encoded = content.encode(state.buffer.encoding, errors="strict")

        parent = path.parent if str(path.parent) else Path(".")
        old_mode = None
        try:
            old_stat = path.stat()
            if old_stat.st_mode & 0o222 == 0:
                return False
            old_mode = stat.S_IMODE(old_stat.st_mode)
        except FileNotFoundError:
            pass

        fd, temporary_path = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        if old_mode is not None:
            os.chmod(temporary_path, old_mode)
        os.replace(temporary_path, path)
        temporary_path = None
        mark_clean(state)
        return True
    except (OSError, RuntimeError, UnicodeError, ValueError):
        return False
    finally:
        if temporary_path is not None:
            try:
                os.unlink(temporary_path)
            except OSError:
                pass


def get_content(state: EditorState, **kwargs) -> str:
    return "\n".join(_line_text(line) for line in state.buffer.lines)


def mark_clean(state: EditorState) -> None:
    """Record the current document as the saved baseline."""
    state.clean_snapshot = BufferSnapshot(
        lines=[BufferLine(
            text=line.text,
            justify=line.justify,
            read_only=line.read_only,
            soft_wrap=line.soft_wrap,
            group_id=line.group_id,
        ) for line in state.buffer.lines],
        newline=state.buffer.newline,
        final_newline=state.buffer.final_newline,
        cursor_x=state.cursor_x,
        cursor_y=state.cursor_y,
    )
    state.modified = False
    state.undo_stack.clear()
    state.redo_stack.clear()
    state.last_typing_at = None


def _line_text(line: BufferLine) -> str:
    text = line.text
    if text.endswith("{f6}"):
        return text[:-4]
    return text
