import inspect
import re
import threading
from collections import deque
from typing import Any, Callable, Optional, Tuple, List, Union, Deque

from . import terminal

from . import settings
from .const import (
    ESC,
    INPUTSTRING_INSERT_MODE_INDICATOR,
    INPUTSTRING_OVERWRITE_MODE_INDICATOR,
    INPUTSTRING_ACCEPT_HINT,
)
from .echo import echo, rendered_length, echo_traceback
from .inputorigin import input_origin
from .getch import dispatch_global_message_key, getch_str as getch
from .common import (
    get_cursor_position,
    _current_stream_lock,
    _get_input_dirty,
    _set_input_dirty,
    _input_queue,
    _input_queue_lock,
    mouse_state_push,
    mouse_state_pop,
    bracketed_paste_on,
    bracketed_paste_off,
)
from .getch import begin_raw_session, end_raw_session


def _input_origin(start_row: int, start_col: int, prompt: str):
    """Compatibility wrapper: the origin only. The rule lives in :mod:`bbsengine6.io.inputorigin`."""
    row, col, _window = input_origin(prompt, start_row, start_col, 1)
    return row, col


# --- 0. MANDATORY DEFINITIONS & GLOBALS ---

_inputstring_lock = threading.Lock()

# Compiled regex pattern for word character matching (\w includes letters, digits, underscore)
_WORD_CHAR_PATTERN = re.compile(r"\w")

# Type alias for key handler functions
# Regular handlers return (buffer, curpos, scroll_offset)
# Enter handler returns (buffer, curpos, scroll_offset, accepted, need_redraw)
KeyHandler = Callable[
    [str, int, int, int], Union[Tuple[str, int, int], Tuple[str, int, int, bool, bool]]
]


class InputHistory:
    """Thread-safe input history management matching GNU readline behavior.

    Features:
    - Bounded circular buffer (default 500 entries)
    - No duplicate filtering (shell/app handles this)
    - No persistence (in-memory only)
    - UP/DOWN arrow navigation with position tracking

    Thread safety: All public methods protected by internal lock.

    Example:
        history = InputHistory(maxsize=500)
        history.add_entry("some command")
        prev = history.get_previous()  # Navigate UP
        next_val = history.get_next()  # Navigate DOWN
    """

    def __init__(self, maxsize: int | None = None):
        """Initialize bounded history with max size.

        Args:
            maxsize: Maximum number of entries to keep (default: io setting
                ``inputstring_history_size``, 500 matching GNU readline). Read when called.
        """
        if maxsize is None:
            maxsize = settings.get("inputstring_history_size")
        self._history: Deque[str] = deque(maxlen=maxsize)
        self._current_index: int = -1  # -1 = at end (new input position)
        self._lock = threading.Lock()

    def add_entry(self, text: str) -> None:
        """Add entry to history. Auto-evicts oldest if at maxsize.

        GNU readline always adds entries (no dedup), shell/app handles HISTCONTROL filtering.
        """
        with self._lock:
            # GNU readline always adds (no dedup), shell handles this
            if text:  # Don't add empty entries
                self._history.append(text)
            # Reset position to "end" for next navigation
            self._current_index = -1

    def get_previous(self) -> Optional[str]:
        """Navigate to previous entry (UP arrow).

        Returns:
            History entry or None if at oldest entry.
        """
        with self._lock:
            if not self._history:
                return None

            # First UP from end (-1) goes to last entry
            if self._current_index == -1:
                self._current_index = len(self._history) - 1
            # Further UPs go backward
            elif self._current_index > 0:
                self._current_index -= 1
            else:
                # Already at oldest, stay there
                return self._history[0]

            return self._history[self._current_index]

    def get_next(self) -> Optional[str]:
        """Navigate to next entry (DOWN arrow).

        Returns:
            History entry or None if at newest/end.
        """
        with self._lock:
            if not self._history or self._current_index == -1:
                return None

            if self._current_index < len(self._history) - 1:
                self._current_index += 1
                return self._history[self._current_index]
            else:
                # At newest, DOWN goes to "end" (new input)
                self._current_index = -1
                return None

    def reset_position(self) -> None:
        """Reset to end of history (called when user types new text)."""
        with self._lock:
            self._current_index = -1

    def get_all(self) -> List[str]:
        """Return copy of all history entries (for debugging/export)."""
        with self._lock:
            return list(self._history)

    def clear(self) -> None:
        """Clear all history entries and reset position."""
        with self._lock:
            self._history.clear()
            self._current_index = -1


class Completer:
    """Callable class for tab completion.

    Usage:
        def get_matches_fn(prefix, **kwargs):
            return ["match1", "match2"]

        completer = Completer(get_matches_fn)
        inputstring("Prompt: ", completer=completer)

    Or with a class method:
        class PlayerCompleter(Completer):
            def get_matches(self, prefix, **kwargs):  # noqa: PLE
                return db.query("SELECT name FROM players WHERE name LIKE ?", prefix + "%", **kwargs)

        inputstring("Select player: ", completer=PlayerCompleter(conn=db_conn))

    Or with database parameters:
        completer = Completer(get_matches_fn, conn=db_conn, pool=thread_pool)
        inputstring("Prompt: ", completer=completer)
    """

    def __init__(
        self,
        get_matches: Optional[Callable[[str], Optional[List[str]]]] = None,
        **kwargs,
    ):
        """Initialize with optional get_matches function and kwargs.

        Args:
            get_matches: Function that takes prefix and returns list of matches.
            **kwargs: Arbitrary parameters (e.g., conn, pool) passed to get_matches.
        """
        # Only set if explicitly passed - don't override subclass methods
        if get_matches is not None:
            self._get_matches_func = get_matches
        # Store kwargs for use by get_matches in subclass
        self.kwargs: dict = kwargs

    def get_matches(self, prefix: str, **kwargs) -> Optional[List[str]]:
        """Override this in subclass or pass function to constructor.

        Args:
            prefix: The text prefix to match against.
            **kwargs: Additional parameters (e.g., conn, pool) passed from inputstring.

        Returns:
            List of matching strings, or None if no matches.
        """
        # Merge stored kwargs with call-time kwargs (call-time takes precedence)
        merged_kwargs = {**self.kwargs, **kwargs}

        # Check for stored function first
        if hasattr(self, "_get_matches_func") and self._get_matches_func is not None:
            if not callable(self._get_matches_func):
                return None

            try:
                sig = inspect.signature(self._get_matches_func)
            except (ValueError, TypeError):
                # If signature inspection fails, try calling with all kwargs
                try:
                    return self._get_matches_func(prefix, **merged_kwargs)
                except TypeError:
                    return None

            # If function has **kwargs, pass everything
            if any(p.kind == p.VAR_KEYWORD for p in sig.parameters.values()):
                return self._get_matches_func(prefix, **merged_kwargs)

            # Otherwise, only pass arguments that are in the signature
            filtered_kwargs = {
                k: v for k, v in merged_kwargs.items() if k in sig.parameters
            }
            return self._get_matches_func(prefix, **filtered_kwargs)
        return None

    def __call__(self, buffer: str, **kwargs) -> List[str]:
        """Called by inputstring to get completions.

        Args:
            buffer: Current input buffer
            **kwargs: Additional parameters passed to get_matches (including curpos)

        Returns:
            List of matching strings (never None, returns [] if no matches)
        """
        curpos = kwargs.get("curpos", len(buffer))
        prefix, word_start, word_end = get_current_word(buffer, curpos)
        # Get the actual word to match (not the prefix before it)
        word = buffer[word_start:word_end]
        result = self.get_matches(word, **kwargs)
        return result if result is not None else []


# Clipboard buffer for cut/yank operations lives on the interaction (see _yank_buffer()).
# MUST be accessed only within _yank_buffer_lock.
_yank_buffer_lock = threading.Lock()

_key_actions_lock = threading.Lock()


def move_cursor(row: int, col: int) -> None:
    """Move cursor to absolute terminal position (1-indexed).

    Args:
        row: Terminal row (1-indexed)
        col: Terminal column (1-indexed)
    """
    echo(f"{{curpos:{row},{col}}}", end="", flush=True)


def get_current_word(buffer: str, curpos: int) -> Tuple[str, int, int]:
    r"""Returns (prefix, word_start_index, word_end_index).

    Finds the word at the current cursor position and returns:
    - prefix: text before the word
    - word_start: starting index of the word
    - word_end: ending index of the word

    Words are defined as \w+ sequences (alphanumeric and underscore).
    """
    if curpos > len(buffer):
        curpos = len(buffer)

    # Find word boundaries (words are \w+ sequences: letters, digits, underscore)
    word_end = curpos
    while word_end < len(buffer) and _WORD_CHAR_PATTERN.match(buffer[word_end]):
        word_end += 1

    word_start = curpos
    while word_start > 0 and _WORD_CHAR_PATTERN.match(buffer[word_start - 1]):
        word_start -= 1

    prefix = buffer[:word_start]
    return prefix, word_start, word_end


def common_prefix(matches: List[str]) -> str:
    """Find the common prefix of a list of strings.

    Args:
        matches: List of strings.

    Returns:
        The common prefix string, or empty string if no common prefix.
    """
    if not matches:
        return ""
    if len(matches) == 1:
        return matches[0]

    # Find minimum length
    min_len = min(len(m) for m in matches)
    if min_len == 0:
        return ""

    # Find common prefix
    for i in range(min_len):
        c = matches[0][i]
        for m in matches[1:]:
            if m[i] != c:
                return matches[0][:i]

    return matches[0][:min_len]


def adjust_scroll_offset(curpos: int, scroll_offset: int, max_width: int) -> int:
    """Adjust scroll offset to keep cursor visible.

    Ensures the cursor at position `curpos` remains visible in a display window
    of width `max_width` starting at `scroll_offset`.

    Args:
        curpos: Current cursor position in buffer
        scroll_offset: Current start of visible window
        max_width: Width of display window

    Returns:
        Adjusted scroll_offset (guaranteed >= 0)
    """
    if curpos >= scroll_offset + max_width:
        scroll_offset = curpos - max_width + 1
    elif curpos < scroll_offset:
        scroll_offset = curpos
    if scroll_offset < 0:
        scroll_offset = 0
    return scroll_offset


# --- 1. Key Actions ---
#
# The key table belongs to the current interaction (see _key_actions()). The
# module-level name KEY_ACTIONS reads through to it, so `inputstring.KEY_ACTIONS` is the
# table of the interaction in effect. A new interaction starts from _BUILTIN_KEY_ACTIONS,
# which is filled in at the bottom of this module.
_BUILTIN_KEY_ACTIONS: dict[str, KeyHandler] = {}


def _interaction():
    """The interaction in effect for this context (see bbsengine6.interaction)."""
    from ..interaction import current_session

    return current_session()


def _key_actions() -> dict[str, KeyHandler]:
    """The current interaction's key table (copied from the built-ins on first use)."""
    it = _interaction()
    if it.key_actions is None:
        it.key_actions = dict(_BUILTIN_KEY_ACTIONS)
    return it.key_actions


def _key_actions_of(it) -> dict[str, KeyHandler]:
    """The key table of ``it``, copied from the built-ins on first read."""
    if it.key_actions is None:
        it.key_actions = dict(_BUILTIN_KEY_ACTIONS)
    return it.key_actions


def _key_action_saved_of(it) -> dict[str, list[KeyHandler | None]]:
    if it.key_action_saved is None:
        it.key_action_saved = {}
    return it.key_action_saved


def _saved_map() -> dict[str, list[KeyHandler | None]]:
    """Handlers replaced by add_key_mapping(), most recent last, per key, for this interaction.

    remove_key_mapping() pops one entry and puts the earlier handler back, so an override
    (for example the editor taking KEY_LEFT) does not erase the default for later prompts.
    """
    it = _interaction()
    if it.key_action_saved is None:
        it.key_action_saved = {}
    return it.key_action_saved


def _yank_buffer() -> list:
    """The clipboard for cut and yank, owned by the current interaction."""
    return _interaction().yank_buffer


def _snapshot_stack() -> list[dict]:
    return _interaction().key_snapshot_stack


def add_key_mapping(key_string: str, action_lambda: KeyHandler) -> None:
    """Register a key handler function, replacing any current handler for the key.

    Pair each call with remove_key_mapping() to restore the previous handler.

    Args:
        key_string: Key name (e.g., 'KEY_LEFT', 'KEY_ENTER')
        action_lambda: Handler function with signature (buffer, curpos, scroll_offset, max_width) -> tuple
    """
    with _key_actions_lock:
        table = _key_actions()
        _saved_map().setdefault(key_string, []).append(table.get(key_string))
        table[key_string] = action_lambda


def remove_key_mapping(key_string: str) -> None:
    """Undo the most recent add_key_mapping() for this key.

    Restores the handler that was in place before it. If the key had no handler
    before any add, the key is removed.

    Args:
        key_string: Key name to restore or remove
    """
    with _key_actions_lock:
        table = _key_actions()
        saved_map = _saved_map()
        saved = saved_map.get(key_string)
        if saved:
            previous = saved.pop()
            if not saved:
                del saved_map[key_string]
            if previous is None:
                table.pop(key_string, None)
            else:
                table[key_string] = previous
        else:
            # No recorded override: keep the old behavior of removing the key.
            table.pop(key_string, None)


# --- 2. Helper Functions ---


def handle_left(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Move cursor left one position. Beeps if already at start."""
    if curpos > 0:
        curpos -= 1
    else:
        echo("{bell}", end="", flush=True)
    return buffer, curpos, scroll_offset


def handle_right(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Move cursor right one position. Beeps if already at end."""
    if curpos < len(buffer):
        curpos += 1
    else:
        echo("{bell}", end="", flush=True)
    return buffer, curpos, scroll_offset


def handle_home(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Jump cursor to beginning of line."""
    return buffer, 0, 0


def handle_end(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Jump cursor to end of line."""
    curpos = len(buffer)
    return buffer, curpos, scroll_offset


def handle_backspace(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Delete character before cursor. Beeps if already at start."""
    if curpos > 0:
        buffer = buffer[: curpos - 1] + buffer[curpos:]
        curpos -= 1
    else:
        echo("{bell}", end="", flush=True)
    return buffer, curpos, scroll_offset


def handle_cuttobol(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Cut from beginning of line to cursor and store in yank buffer."""
    cut_text = buffer[:curpos]
    with _yank_buffer_lock:
        if cut_text:
            _yank_buffer()[:] = [cut_text]
    buffer = buffer[curpos:]
    return buffer, 0, 0


def handle_cutpreviousword(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    r"""Cut the previous word from buffer and store in yank buffer.

    Uses \w word boundary matching (consistent with get_current_word).
    """
    word_end = curpos
    while word_end > 0 and not _WORD_CHAR_PATTERN.match(buffer[word_end - 1]):
        word_end -= 1
    word_start = word_end
    while word_start > 0 and _WORD_CHAR_PATTERN.match(buffer[word_start - 1]):
        word_start -= 1
    if word_start == word_end:
        return buffer, curpos, scroll_offset
    cut_text = buffer[word_start:curpos]
    with _yank_buffer_lock:
        if cut_text:
            _yank_buffer()[:] = [cut_text]
    buffer = buffer[:word_start] + buffer[curpos:]
    return buffer, word_start, scroll_offset


def handle_yank(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Paste yank buffer contents at cursor position.

    Note: Pasting may cause buffer to exceed max_len - validation happens in main loop.
    """
    with _yank_buffer_lock:
        yank_text = "\n".join(_yank_buffer())
    buffer = buffer[:curpos] + yank_text + buffer[curpos:]
    return buffer, curpos + len(yank_text), scroll_offset


def handle_help(
    buffer: str,
    curpos: int,
    scroll_offset: int,
    max_width: int,
    f1_help: str | Callable[[], str] | None = None,
    help: str | Callable[[], str] | None = None,
) -> Tuple[str, int, int]:
    """Display F1 help text as simple vertical list below current input line."""
    help_text = f1_help if f1_help is not None else help
    if help_text is None:
        return buffer, curpos, scroll_offset

    text: str
    if callable(help_text):
        text = help_text()
    else:
        text = str(help_text)

    lines = text.split("\n") if text is not None else []
    for line in lines:
        echo(f"{{var:labelcolor}}{line}{{var:inputcolor}}", flush=True)

    _set_input_dirty(True)
    return buffer, curpos, scroll_offset


# --- NEW HANDLERS (Phase 3) ---


def handle_history_previous(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Navigate to previous command in history (UP arrow)."""
    # Will be properly implemented to use InputHistory in the main loop
    # For now, just pass through (no-op until enabled)
    return buffer, curpos, scroll_offset


def handle_history_next(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Navigate to next command in history (DOWN arrow)."""
    # Will be properly implemented to use InputHistory in the main loop
    # For now, just pass through (no-op until enabled)
    return buffer, curpos, scroll_offset


def _delete_at_cursor(
    buffer: str,
    curpos: int,
    scroll_offset: int,
    *,
    beep_on_error: bool,
) -> Tuple[str, int, int]:
    """Delete one character at the cursor, optionally beeping at end-of-buffer."""
    if curpos >= len(buffer):
        if beep_on_error:
            echo("{bell}", end="", flush=True)
        return buffer, curpos, scroll_offset
    return buffer[:curpos] + buffer[curpos + 1 :], curpos, scroll_offset


def _move_page(
    buffer: str,
    curpos: int,
    scroll_offset: int,
    max_width: int,
    *,
    pagesize: int,
    forward: bool,
) -> Tuple[str, int, int]:
    """Move by a page and adjust the scroll offset to keep the cursor visible."""
    if forward:
        new_curpos = min(len(buffer), curpos + pagesize)
        new_scroll = (
            new_curpos - max_width + 1
            if new_curpos >= scroll_offset + max_width
            else scroll_offset
        )
    else:
        new_curpos = max(0, curpos - pagesize)
        new_scroll = new_curpos if new_curpos < scroll_offset else scroll_offset
    return buffer, new_curpos, new_scroll


def handle_delete(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Delete character at cursor position (DELETE key).

    Gracefully no-ops if at or past end of buffer.
    """
    return _delete_at_cursor(
        buffer, curpos, scroll_offset, beep_on_error=True
    )


def handle_insert_toggle(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Toggle between insert and overwrite mode (INSERT key).

    Stores mode in a context variable that will be passed via kwargs.
    """
    # Mode state is managed in the main input loop via kwargs
    # This handler just signals that a redraw is needed
    return buffer, curpos, scroll_offset


def handle_pageup(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Jump cursor backwards by pagesize (PAGE UP key)."""
    # Preserve the legacy default; inputstring's per-call handler uses its pagesize.
    return _move_page(
        buffer, curpos, scroll_offset, max_width, pagesize=10, forward=False
    )


def handle_pagedown(
    buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Jump cursor forwards by pagesize (PAGE DOWN key)."""
    # Preserve the legacy default; inputstring's per-call handler uses its pagesize.
    return _move_page(
        buffer, curpos, scroll_offset, max_width, pagesize=10, forward=True
    )


def handle_function_key(
    key_name: str, buffer: str, curpos: int, scroll_offset: int, max_width: int
) -> Tuple[str, int, int]:
    """Dispatch function keys (F1-F12) to handlers or custom callbacks.

    F1: Special handling for help display (inline below input)
    F2-F12: Dispatch to function_key_handlers dict if provided
    """
    # This will be called from lambda wrappers in KEY_ACTIONS
    # Actual implementation deferred to main loop where kwargs are available
    return buffer, curpos, scroll_offset


# --- ENTER KEY HANDLER ---


def handle_key_enter(
    buffer: str,
    curpos: int,
    scroll_offset: int,
    max_width: int,
    *,
    verify: Optional[Callable[[str], bool]],
    args: Optional[Any],
    prompt: str,
    mask: Optional[str],
    start_row: int,
    start_col: int,
    input_col_start: int,
    noneok: bool,
    filter_pattern: Optional[str] = None,
    **kwargs: Any,
) -> Tuple[str, int, int, bool, bool]:
    """Process Enter key with optional verification.

    Returns (buffer, curpos, scroll_offset, accepted, need_redraw)

    Args:
        verify: Optional callable that validates input. Signature: verify(buffer, **kwargs) -> bool
        args: Application namespace (passed to verify via kwargs if needed)
        **kwargs: Additional parameters passed to verify
    """
    echo("{f6}", end="", flush=True)

    # Empty input is rejected unless the caller allows it (noneok=True is the default).
    # Rejection beeps and reprompts; the buffer is already empty, so only a redraw.
    if buffer == "" and not noneok:
        echo("{BEL}", end="", flush=True)
        return buffer, curpos, scroll_offset, False, True

    # filter: whole-buffer regex. A value that does not match is rejected like a
    # failed verify (beep and reprompt). Checked before verify, which is for the
    # caller's own rules.
    if (
        filter_pattern is not None
        and buffer != ""
        and not re.fullmatch(filter_pattern, buffer)
    ):
        echo("{BEL}", end="", flush=True)
        return buffer, curpos, scroll_offset, False, True

    # No verify → accept immediately
    if not callable(verify):
        return buffer, curpos, scroll_offset, True, True

    # Run verify with buffer and kwargs (pass args through kwargs if provided)
    try:
        verify_kwargs = dict(kwargs)
        if args is not None:
            verify_kwargs["args"] = args
        ok = verify(buffer, **verify_kwargs)
    except Exception as e:
        echo_traceback(f"io.inputstring.handle_key_enter.100: {e}")
        ok = False

    if ok:
        return buffer, curpos, scroll_offset, True, True
    else:
        echo("{BEL}", end="", flush=True)

    # Verification failed — redraw
    redraw_line(
        prompt,
        buffer,
        max_width,
        start_row,
        start_col,
        curpos,
        scroll_offset,
        max_width,
        mask,
    )

    return buffer, curpos, scroll_offset, False, True


# --- 3. Tab Completion Logic ---


def handle_tab_manager(
    buffer,
    curpos,
    scroll_offset,
    max_width,
    completer,
    last_matches,
    tab_count,
    prompt,
    max_len,
    start_row,
    start_col,
    **kwargs,
):

    # Get the word first to determine if we need all matches
    prefix, word_start, word_end = get_current_word(buffer, curpos)
    word = buffer[word_start:word_end]

    # If empty word, try to get all matches by passing empty string
    # Completers should return all matches when called with empty string
    # Per the completer contract (io_inputstring.spec, Tab Completion), the
    # completer receives the word under the cursor, not the whole line.
    completer_kwargs = dict(kwargs)
    completer_kwargs["curpos"] = curpos
    if getattr(completer, "accepts_full_buffer", False):
        completer_kwargs.update(
            full_buffer=buffer,
            word_start=word_start,
            word_end=word_end,
        )
    matches = completer(word, **completer_kwargs)

    if not matches:
        echo("{bell}", end="", flush=True)
        return buffer, curpos, scroll_offset, last_matches, tab_count, start_row

    # If empty word (user pressed tab with nothing typed), show all matches
    if not word:
        # Tab, Tab on an empty word lists every completion. A further Tab, after
        # the list is already shown, rings the bell: nothing new will appear.
        if matches == last_matches and tab_count >= 2:
            echo("{bell}", end="", flush=True)
            return buffer, curpos, scroll_offset, last_matches, tab_count, start_row

        # First or second tab with empty word - show all matches in columns
        echo("\n")
        lines_printed = print_matches(matches)

        # Adjust start_row if we scrolled
        rows = terminal.lines()
        if start_row + lines_printed > rows:
            start_row -= start_row + lines_printed - rows
        if start_row < 1:
            start_row = 1

        redraw_line(
            prompt,
            buffer,
            max_len,
            start_row,
            start_col,
            curpos,
            scroll_offset,
            max_width,
        )
        return buffer, curpos, scroll_offset, matches, 1, start_row

    # If single match and user presses tab again, ring bell (no other options)
    if matches == last_matches and len(last_matches) == 1 and tab_count >= 1:
        echo("{bell}", end="", flush=True)
        return buffer, curpos, scroll_offset, last_matches, tab_count, start_row

    if len(matches) == 1:
        word = matches[0]
        candidate = buffer[:word_start] + word + buffer[word_end:]
        if len(candidate) > max_len:
            echo("{bell}", end="", flush=True)
            return buffer, curpos, scroll_offset, matches, tab_count, start_row
        buffer = candidate
        curpos = word_start + len(word)

        scroll_offset = adjust_scroll_offset(curpos, scroll_offset, max_width)

        redraw_line(
            prompt,
            buffer,
            max_len,
            start_row,
            start_col,
            curpos,
            scroll_offset,
            max_width,
        )
        return buffer, curpos, scroll_offset, matches, 1, start_row

    if matches == last_matches and tab_count == 1:
        echo("\n")
        lines_printed = print_matches(matches)
        echo("\n")

        # Adjust start_row if we scrolled
        rows = terminal.lines()
        # +1 for the extra newline
        total_lines = lines_printed + 1
        if start_row + total_lines > rows:
            start_row -= start_row + total_lines - rows
        if start_row < 1:
            start_row = 1

        redraw_line(
            prompt,
            buffer,
            max_len,
            start_row,
            start_col,
            curpos,
            scroll_offset,
            max_width,
        )
        return buffer, curpos, scroll_offset, [], 0, start_row

    lcp = common_prefix(matches)
    if lcp and lcp != word:
        buffer = buffer[:word_start] + lcp + buffer[word_end:]
        curpos = word_start + len(lcp)

        scroll_offset = adjust_scroll_offset(curpos, scroll_offset, max_width)

        redraw_line(
            prompt,
            buffer,
            max_len,
            start_row,
            start_col,
            curpos,
            scroll_offset,
            max_width,
        )

    return buffer, curpos, scroll_offset, matches, 1, start_row


# --- 4. Display Functions ---


# The INS/OVR marker is a bottom-bar fragment owned by the prompt in progress. It is
# registered when the prompt starts and removed when it returns, so the bar shows the
# mode only while the prompt is active.
def _mode_state() -> dict:
    """The INS/OVR fragment state for the current interaction."""
    return _interaction().mode_fragment


def _mode_fragment(**_kwargs) -> str:
    return INPUTSTRING_INSERT_MODE_INDICATOR if _mode_state()["insert"] else INPUTSTRING_OVERWRITE_MODE_INDICATOR


def _show_accept_hint(paint: bool = True) -> bool:
    """Push the "press enter" left side onto the bottom bar stack, if the bar is up.

    Returns True only when a frame was pushed, so the caller pops exactly what it pushed. Does
    nothing unless ``paint`` is true and ``bottombar.init()`` has run; push() itself always repaints,
    so the initialized check has to happen here.
    """
    if not paint:
        return False
    try:
        from .. import bottombar as _bottombar
    except Exception:
        return False
    if not _bottombar.is_initialized():
        return False
    try:
        _bottombar.push(left=INPUTSTRING_ACCEPT_HINT)
    except Exception:
        return False
    return True


def _hide_accept_hint(pushed: bool) -> None:
    """Pop the frame that _show_accept_hint pushed. A no-op when this call pushed nothing."""
    if not pushed:
        return
    try:
        from .. import bottombar as _bottombar
    except Exception:
        return
    try:
        _bottombar.pop()
    except Exception:
        return


def _show_mode(insert_mode: bool, paint: bool = True) -> None:
    """Register the MODE fragment (if needed), set the mode, and redraw the bottom bar.

    Silent when there is no bottom bar to draw on (no tty, or the module is not
    available): editing behaves the same either way. With ``paint=False`` the mode is
    still tracked, but the bar is not drawn.
    """
    try:
        from .. import bottombar as _bottombar
    except Exception:
        return
    _mode_state()["insert"] = insert_mode
    try:
        if _mode_state()["item"] is None:
            _mode_state()["item"] = _bottombar.register_bottombar_fragment(_mode_fragment)
        if paint:
            _bottombar.repaint()
    except Exception:
        return


def _hide_mode(paint: bool = True) -> None:
    """Unregister the MODE fragment and redraw the bottom bar without it."""
    try:
        from .. import bottombar as _bottombar
    except Exception:
        return
    item = _mode_state()["item"]
    _mode_state()["item"] = None
    try:
        if item is not None:
            _bottombar.unregister_bottombar_fragment(item)
        if paint:
            _bottombar.repaint()
    except Exception:
        return


def _start_field_here(prompt: str, start_row: int, start_col: int, max_width: int) -> tuple:
    """Draw the prompt where the cursor is now, and return the input origin after it: (row, col, window).

    No absolute move is sent: the caller has already placed the cursor (a frame's relative moves), so the prompt is drawn
    from there. An absolute move to a row taken from the cursor query lands on the wrong row when the reply is stale.
    """
    # The tracked cursor is the start the field was given (the query's reply, or the cursor the caller left), so the origin
    # read below is the same place. Nothing here sends an absolute position.
    from .common import _get_terminal_state

    state = _get_terminal_state()
    state.cursor_row, state.cursor_col = start_row, start_col
    echo(prompt, end="", flush=True, wordwrap=False)
    # The input starts where the prompt left the cursor (after an {f6}: the row below). Read it before the bottom
    # bar is painted, since the bar saves and restores the cursor around its paint.
    row, col, window = input_origin(prompt, start_row, start_col, max_width)
    return row, col, window


def _cursor_origin_or_default() -> tuple:
    """Where the field starts: the terminal's cursor, else the cursor the caller left, else row 1, column 1.

    A terminal that does not answer the cursor query (a pipe, a dumb terminal) raises TimeoutError. The field then starts
    where the caller placed the cursor (a frame's {curpos}), read from the tracked cursor, rather than re-homing to the top
    of the screen. Only when nothing is tracked does it fall back to row 1, column 1.
    """
    try:
        pos = get_cursor_position()
    except TimeoutError:
        pos = None
    if isinstance(pos, tuple) and len(pos) == 2:
        return (int(pos[0]), int(pos[1]))
    from .common import _get_terminal_state

    state = _get_terminal_state()
    row = getattr(state, "cursor_row", None)
    col = getattr(state, "cursor_col", None)
    if isinstance(row, int) and isinstance(col, int) and row >= 1 and col >= 1:
        return (row, col)
    return (1, 1)


def _field_text(mask: Optional[str], typed: str) -> Optional[str]:
    """What the field shows for ``typed``, or None when it shows nothing.

    ``mask`` is the one rule for every redraw:
      * ``None``: the typed text itself (the default for a plain prompt).
      * ``""``: nothing. The field is not cleared or written, and the cursor stays at the field's start.
      * a character: that character once per typed character (``"*"`` gives ``"***"``).
    """
    if mask is None:
        return typed
    if mask == "":
        return None
    return mask * len(typed)


def redraw_line(
    prompt: str,
    buffer: str,
    max_len: int,
    start_row: int,
    start_col: int,
    curpos: int,
    scroll_offset: int,
    max_width: int,
    mask: Optional[str] = None,
    insert_mode: bool = True,
) -> None:
    """Clear and redraw the input line at the specified position.

    Handles both regular and masked (password) input display.

    Args:
        insert_mode: If False, shows [OVR] indicator; if True, shows [INS].
    """
    full_prompt = prompt

    echo(f"{{curpos:{start_row},{start_col}}}", end="", flush=True)
    echo(full_prompt, end="", flush=True, wordwrap=False)
    start_row, input_col_start, _window = input_origin(full_prompt, start_row, start_col, max_width)
    echo(f"{{curpos:{start_row},{input_col_start}}}", end="", flush=True)

    display_str = buffer[scroll_offset : scroll_offset + max_width]

    shown = _field_text(mask, display_str)
    if shown is not None:
        # Blank the whole text window first. Without this, a shorter window drawn over an
        # earlier, longer one leaves the old tail on the row (the duplicated "shed)").
        echo(f"{{curpos:{start_row},{input_col_start}}}{' ' * max_width}", end="", flush=True, wordwrap=False)
        echo(f"{{curpos:{start_row},{input_col_start}}}", end="", flush=True)
        echo(shown, end="", flush=True, raw=(mask is None), wordwrap=False)

    # An empty mask displays nothing and keeps the cursor at the field's start, so the cursor does not move.
    if mask != "":
        echo(
            f"{{curpos:{start_row},{input_col_start + (curpos - scroll_offset)}}}",
            end="",
            flush=True,
        )


def print_matches(matches: List[str]) -> int:
    """Print tab completion matches in columns.

    Args:
        matches: List of match strings to display.

    Returns:
        Number of lines printed. Returns 0 if matches is empty or terminal has no width.
    """
    if not matches:
        return 0

    cols = terminal.columns()
    if cols <= 0:
        return 0

    longest = max(len(m) for m in matches) + 2
    per_line = max(1, cols // longest)

    for i, m in enumerate(matches, 1):
        echo(m.ljust(longest), end="")
        if i % per_line == 0:
            echo("{f6}", end="")
    if len(matches) % per_line != 0:
        echo("{f6}", end="")

    return (len(matches) + per_line - 1) // per_line


# --- 5. Initial Key Mappings ---
#
# The built-in table every interaction starts from. Written here, before any interaction
# exists, so it goes straight into _BUILTIN_KEY_ACTIONS.

def _builtin(key_string: str, handler: KeyHandler) -> None:
    _BUILTIN_KEY_ACTIONS[key_string] = handler


_builtin("KEY_LEFT", handle_left)
_builtin("KEY_RIGHT", handle_right)
_builtin("KEY_HOME", handle_home)
_builtin("KEY_CTRL_A", handle_home)
_builtin("KEY_END", handle_end)
_builtin("KEY_CTRL_E", handle_end)
_builtin("KEY_BACKSPACE", handle_backspace)
_builtin("KEY_CUTTOBOL", handle_cuttobol)
_builtin("KEY_CTRL_W", handle_cutpreviousword)
_builtin("KEY_YANK", handle_yank)

# NEW: History navigation (Phase 4)
_builtin("KEY_UP", handle_history_previous)
_builtin("KEY_DOWN", handle_history_next)

# NEW: Additional editing keys (Phase 4)
_builtin("KEY_DELETE", handle_delete)
_builtin("KEY_INSERT", handle_insert_toggle)
_builtin("KEY_PAGEUP", handle_pageup)
_builtin("KEY_PAGEDOWN", handle_pagedown)

# Function keys (Phase 4)
# KEY_F1 is handled dynamically with f1_help context per-call, not registered at module load
_builtin("KEY_F2", lambda b, c, s, m: handle_function_key("KEY_F2", b, c, s, m))
_builtin("KEY_F3", lambda b, c, s, m: handle_function_key("KEY_F3", b, c, s, m))
_builtin("KEY_F4", lambda b, c, s, m: handle_function_key("KEY_F4", b, c, s, m))
_builtin("KEY_F5", lambda b, c, s, m: handle_function_key("KEY_F5", b, c, s, m))
_builtin("KEY_F6", lambda b, c, s, m: handle_function_key("KEY_F6", b, c, s, m))
_builtin("KEY_F7", lambda b, c, s, m: handle_function_key("KEY_F7", b, c, s, m))
_builtin("KEY_F8", lambda b, c, s, m: handle_function_key("KEY_F8", b, c, s, m))
_builtin("KEY_F9", lambda b, c, s, m: handle_function_key("KEY_F9", b, c, s, m))
_builtin(
    "KEY_F10", lambda b, c, s, m: handle_function_key("KEY_F10", b, c, s, m)
)
_builtin(
    "KEY_F11", lambda b, c, s, m: handle_function_key("KEY_F11", b, c, s, m)
)
_builtin(
    "KEY_F12", lambda b, c, s, m: handle_function_key("KEY_F12", b, c, s, m)
)

# --- 6. MAIN INPUT FUNCTION ---


# Per-call key snapshots: _inputstring_body pushes the handlers it is about to
# replace; inputstring() pops and restores them in its finally block.
def _restore_key_snapshot(depth: int) -> None:
    """Restore handlers replaced by prompts deeper than `depth`, innermost first.

    `depth` is the stack size when the prompt started, so a prompt that failed
    before pushing does not pop a snapshot that belongs to an outer call.
    """
    with _key_actions_lock:
        stack = _snapshot_stack()
        table = _key_actions()
        while len(stack) > depth:
            snap = stack.pop()
            for key, previous in snap.items():
                if previous is None:
                    table.pop(key, None)
                else:
                    table[key] = previous


def inputstring(
    prompt: str = "> ",
    oldvalue: str = "",
    /,
    history: bool = False,
    pagesize: int | None = None,
    beep_on_error: bool = True,
    f1_help: Union[str, Callable[[], str], None] = None,
    help: Union[str, Callable[[], str], None] = None,
    function_key_handlers: Optional[dict] = None,
    bottombar: bool = True,
    accept_hint: bool = True,
    **kwargs,
) -> str:
    """Read a line of text from the terminal with full line editing support.

    Args:
        prompt: Display prompt (default: "> ")
        oldvalue: Pre-fill buffer with this value (default: "")
        history: Enable UP/DOWN command history navigation (default: False)
            When True, UP/DOWN arrows navigate through previously entered inputs.
            Implements GNU readline-compatible history (500 entry default).
            Each inputstring() call has independent history.
            No duplicate filtering (app handles via shell or own logic).
            Non-persistent (in-memory only, not saved to disk).
        pagesize: Number of characters PAGE UP/DOWN jump (default: 10)
            PAGE UP: Jump backwards by pagesize chars
            PAGE DOWN: Jump forwards by pagesize chars
        beep_on_error: Beep on errors like DELETE at end of buffer (default: True)
            If False, no beep; if True, beep when error occurs
        f1_help: Help text or function for F1 key (default: None)
            - str: Display as-is inline below prompt
            - callable: Call with no args, display return value
            - None: F1 is no-op
            Help is displayed inline without interrupting input.
        help: Alias for f1_help for consistency with inputchoice (default: None)
        function_key_handlers: Dict mapping KEY_F2-KEY_F12 to callables (default: None)
            Example:
                def handle_f2(buffer, curpos, scroll_offset, max_width):
                    return buffer, curpos, scroll_offset

                inputstring(
                    function_key_handlers={
                        "KEY_F2": handle_f2,
                        "KEY_F3": handle_f3,
                    }
                )
            Each handler receives: (buffer, curpos, scroll_offset, max_width)
            Can return 3-tuple to modify input.
        bottombar: Paint the bottom bar while the prompt is active (default: True)
            True: the INS/OVR mode is shown in the bottom bar, repainted when the prompt
            starts, when INSERT is pressed, and when it ends.
            False: the bar is not painted at any of those points. The mode is still
            tracked and editing is unchanged. Use this to keep the bar as it was.
        accept_hint: Accepted for compatibility and ignored. The "press enter" hint is no longer put on the
            bottom bar: inputstring does not push or pop the bar's left side.
        **kwargs: Additional options
            verify: Callable[(str) -> bool] for input validation
            completer: Completer instance for tab completion
            max_len: Maximum number of characters accepted in the input buffer
                (default 255). This is independent of the visible redraw width.
            max_width: Width in terminal columns of the redraw window (default:
                terminal.columns()). The prompt's visible width is subtracted
                when it shares the input row. This is not an input-length limit;
                values wider than the terminal can wrap redraws onto later rows.
                Use max_len, not max_width, to accept longer command text.
            mask: Character mask for password input
            args: Application namespace (passed to verify)

        For example, ``inputstring("Command: ", max_len=240)`` accepts a long
        command while keeping redraws sized to the terminal. ``max_width=40``
        instead limits the redraw window to 40 columns; it does not cap input.

    Returns:
        Entered text (empty string if cancelled)

    Supported Keys:
        Navigation:
            LEFT, RIGHT: Move cursor one character
            HOME (Ctrl+A): Jump to line start
            END (Ctrl+E): Jump to line end
            PAGE UP/DOWN: Jump by pagesize characters
        History (when history=True):
            UP: Navigate to previous command
            DOWN: Navigate to next command
        Editing:
            BACKSPACE: Delete character before cursor
            DELETE: Delete character at cursor
            INSERT: Toggle insert/overwrite mode
            Ctrl+U: Cut from start of line to cursor
            Ctrl+W: Cut previous word
            Ctrl+Y: Paste cut text
        Submission & Help:
            ENTER: Submit (with optional verify callback)
            TAB: Complete word (with completer)
            F1: Display help (if f1_help provided)
            F2-F12: Custom handlers (if function_key_handlers provided)

    Insert Mode Indicator:
        When INSERT is pressed to toggle modes, prompt shows:
        - "[INS]" when in insert mode (normal)
        - "[OVR]" when in overwrite mode
        This helps users know if typed chars will insert or replace.

    Thread Safety:
        Command history is protected by internal lock.
        Safe to use from multiple threads.

    Backward Compatibility:
        All new parameters are optional with sensible defaults.
        Existing code continues to work unchanged.

    Example:
        # Basic usage (unchanged from original)
        name = inputstring("Enter name: ")

        # With history
        command = inputstring("$ ", history=True)

        # With F1 help
        value = inputstring(
            "Enter value: ",
            f1_help="Enter a number between 1 and 100"
        )
    """
    # Hold the tty in raw mode for the whole prompt, so keys typed between reads
    # are not echoed by the line discipline (the stray arrow-key text).
    key_depth = len(_snapshot_stack())
    saved_mouse = None
    paste_mode = False
    # hint_pushed = _show_accept_hint(paint=bottombar and accept_hint)  # disabled: no 'press enter' in the bottom bar
    hint_pushed = False
    try:
        begin_raw_session()
        saved_mouse = mouse_state_push()
        paste_mode = bracketed_paste_on()
        return _inputstring_body(
            prompt,
            oldvalue,
            history=history,
            pagesize=pagesize,
            beep_on_error=beep_on_error,
            f1_help=f1_help,
            help=help,
            function_key_handlers=function_key_handlers,
            bottombar=bottombar,
            **kwargs,
        )
    finally:
        try:
            _hide_mode(paint=bottombar)  # remove MODE if the body registered it
        finally:
            try:
                _hide_accept_hint(hint_pushed)
            finally:
                try:
                    _restore_key_snapshot(key_depth)
                finally:
                    try:
                        bracketed_paste_off(paste_mode)
                    finally:
                        try:
                            mouse_state_pop(saved_mouse)
                        finally:
                            end_raw_session()


def _take_paste_burst(insert_tabs: bool = False) -> str | None:
    """Return queued plain text when more than one key is already waiting.

    A paste (Ctrl-Shift-V, middle click) delivers many characters at once. Each
    one must be inserted as text, not run as an editing command: a control byte
    such as \x01 would move the cursor.

    Tab is ambiguous: a pasted tab sits between text, but a typed Tab (possibly
    several, e.g. a double Tab) sits at the end of what is queued. A Tab is paste
    text only when text follows it in the queue; a Tab with nothing but Tabs (or
    nothing) after it is left for the key path, so completion still runs.

    Returns the leading run of text (Enter becomes \n, tabs stay \t), or None
    when fewer than two keys are waiting or an escape sequence leads.
    """
    with _input_queue_lock:
        queued = list(_input_queue)
        if len(queued) < 2 or queued[0] == ESC:
            return None

        # Index of the last printable character. Tabs after it are trailing
        # commands. Enter does not count as text: it is a command, so a Tab
        # before a final Enter (a typed double Tab then Enter) still completes.
        last_text = -1
        for i, c in enumerate(queued):
            if c.isprintable() and c != "\t":
                last_text = i

        taken = []
        n = 0
        for i, c in enumerate(queued):
            if c == ESC:
                break
            if c in ("\r", "\n"):
                # Enter ends the batch and stays queued: it is a command, handled by
                # the key path (noneok, filter, verify). Text after it waits.
                break
            if c == "\t" and i > last_text:
                break  # trailing Tab(s): completion, not paste
            if c == "\t" or c.isprintable():
                taken.append(c)
            elif c in ("\x7f", "\x08"):
                # Backspace is an editing key, typed or pasted: stop the batch so
                # the key path deletes a character.
                break
            # other control bytes (\x01 etc.) are dropped from paste text
            n += 1

        if n == 0:
            return None
        for _ in range(n):
            _input_queue.popleft()
        text = "".join(taken)
        return text if text else None


def _inputstring_body(
    prompt: str = "> ",
    oldvalue: str = "",
    history: bool = False,
    pagesize: int | None = None,
    beep_on_error: bool = True,
    f1_help: Union[str, Callable[[], str], None] = None,
    help: Union[str, Callable[[], str], None] = None,
    function_key_handlers: Optional[dict] = None,
    bottombar: bool = True,
    **kwargs,
) -> str:
    """Implementation of inputstring(); see inputstring() for the contract."""

    max_len = kwargs.pop("max_len", 255)
    if isinstance(max_len, bool) or not isinstance(max_len, int) or max_len < 0:
        raise ValueError("max_len must be a non-negative integer")
    max_width: int = kwargs.pop("max_width", None) or terminal.columns()
    mask: str = kwargs.pop("mask", None)
    completer = kwargs.pop("completer", None)
    insert_tabs = bool(kwargs.pop("insert_tabs", False))
    # filter: regex the whole buffer must match on Enter (not per keystroke).
    filter_pattern = kwargs.pop("filter", None)
    if filter_pattern is not None:
        re.compile(filter_pattern)  # fail fast on a bad pattern
    # allowed: characters accepted on typing and paste; others beep and are dropped.
    allowed = kwargs.pop("allowed", None)

    verify = kwargs.pop("verify", None)
    args = kwargs.pop("args", None)  # argparse.Namespace()

    noneok = kwargs.pop("noneok", True)

    # NEW: Initialize history if enabled
    _history = None
    if history:
        _history = InputHistory(
            maxsize=kwargs.pop("history_maxsize", None)
        )

    # The page size is read when the call runs (io setting inputstring_pagesize) unless given.
    if pagesize is None:
        pagesize = settings.get("inputstring_pagesize")

    # NEW: Initialize insert mode tracking
    _insert_mode = True  # Start in insert mode

    # NEW: Remove new parameters from kwargs before passing to handlers
    # These are handled separately and shouldn't be passed to verify() or other handlers
    kwargs.pop("history", None)
    kwargs.pop("pagesize", None)
    kwargs.pop("beep_on_error", None)
    kwargs.pop("f1_help", None)
    kwargs.pop("function_key_handlers", None)

    # NEW: Pass function key handlers and other options to kwargs for use in handlers
    kwargs["_history"] = _history
    kwargs["_history_enabled"] = history
    kwargs["_insert_mode"] = _insert_mode
    kwargs["_function_key_callbacks"] = function_key_handlers or {}
    kwargs["f1_help"] = f1_help
    kwargs["pagesize"] = pagesize
    kwargs["beep_on_error"] = beep_on_error

    if oldvalue is None:
        buffer = ""
    elif isinstance(oldvalue, str):
        buffer = oldvalue
    else:
        buffer = str(oldvalue)
    buffer = buffer[:max_len]
    curpos = len(buffer)

    scroll_offset = 0
    last_matches = []
    tab_count = 0

    start_row, start_col = _cursor_origin_or_default()
    start_row, input_col_start, max_width = _start_field_here(prompt, start_row, start_col, max_width)
    _show_mode(_insert_mode, paint=bottombar)
    # The text starts at the input origin, and its window is the room left on that row: reduced by
    # the prompt when the prompt shares the row, the full width after an {f6} (see inputorigin).
    text_col = input_col_start

    def enter_handler(buffer, curpos, scroll_offset, max_width):
        return handle_key_enter(
            buffer,
            curpos,
            scroll_offset,
            max_width,
            verify=verify,
            args=args,
            prompt=prompt,
            mask=mask,
            start_row=start_row,
            start_col=start_col,
            input_col_start=input_col_start,
            noneok=noneok,
            filter_pattern=filter_pattern,
            **kwargs,
        )

    # NEW: Create closures for handlers that need access to context (history, pagesize, etc.)
    def history_previous_handler(buffer, curpos, scroll_offset, max_width):
        if not _history:
            return buffer, curpos, scroll_offset
        prev_entry = _history.get_previous()
        if prev_entry is not None:
            # Load history entry into buffer
            new_curpos = len(prev_entry)
            return prev_entry, new_curpos, 0
        return buffer, curpos, scroll_offset

    def history_next_handler(buffer, curpos, scroll_offset, max_width):
        if not _history:
            return buffer, curpos, scroll_offset
        next_entry = _history.get_next()
        if next_entry is not None:
            # Load history entry
            new_curpos = len(next_entry)
            return next_entry, new_curpos, 0
        else:
            # At end of history (new input), clear buffer
            return "", 0, 0

    def delete_handler(buffer, curpos, scroll_offset, max_width):
        return _delete_at_cursor(
            buffer, curpos, scroll_offset, beep_on_error=beep_on_error
        )

    def pageup_handler(buffer, curpos, scroll_offset, max_width):
        return _move_page(
            buffer,
            curpos,
            scroll_offset,
            max_width,
            pagesize=pagesize,
            forward=False,
        )

    def pagedown_handler(buffer, curpos, scroll_offset, max_width):
        return _move_page(
            buffer,
            curpos,
            scroll_offset,
            max_width,
            pagesize=pagesize,
            forward=True,
        )

    def insert_toggle_handler(buffer, curpos, scroll_offset, max_width):
        # INSERT key: switch between insert and overwrite. The mode is shown in the
        # bottom bar (see _show_mode), so only the flag changes here.
        nonlocal _insert_mode
        _insert_mode = not _insert_mode
        _show_mode(_insert_mode, paint=bottombar)
        return buffer, curpos, scroll_offset

    def help_handler(buffer, curpos, scroll_offset, max_width):
        return handle_help(
            buffer,
            curpos,
            scroll_offset,
            max_width,
            f1_help=f1_help,
            help=help,
        )

    # NEW: Create closures for function key handlers (F2-F12)
    _function_key_callbacks = function_key_handlers or {}

    def make_function_key_handler(key_name: str):
        """Factory to create closures for F2-F12 handlers."""

        def function_key_handler(
            buffer: str, curpos: int, scroll_offset: int, max_width: int
        ) -> Tuple[str, int, int]:
            if key_name in _function_key_callbacks:
                handler = _function_key_callbacks[key_name]
                # Call the custom handler
                result = handler(buffer, curpos, scroll_offset, max_width)
                if result is not None:
                    return result
            # If no custom handler or handler returns None, return unchanged state
            return buffer, curpos, scroll_offset

        return function_key_handler

    # Keys this call overwrites. Their previous handlers are restored on exit, so a
    # prompt never leaves its closures (or F1 help) in the shared table.
    _per_call_keys = ["KEY_ENTER", "KEY_UP", "KEY_DOWN", "KEY_DELETE", "KEY_PAGEUP",
                      "KEY_PAGEDOWN", "KEY_INSERT", "KEY_F1"] + [f"KEY_F{n}" for n in range(2, 13)]
    with _key_actions_lock:
        table = _key_actions()
        _snapshot_stack().append({k: table.get(k) for k in _per_call_keys})
        table["KEY_ENTER"] = enter_handler
        # Override history handlers with closures
        if _history:
            table["KEY_UP"] = history_previous_handler
            table["KEY_DOWN"] = history_next_handler
        # Override other new handlers with closures
        table["KEY_DELETE"] = delete_handler
        table["KEY_PAGEUP"] = pageup_handler
        table["KEY_PAGEDOWN"] = pagedown_handler
        table["KEY_INSERT"] = insert_toggle_handler
        table["KEY_F1"] = help_handler
        # NEW: Override function key handlers with closures
        for key_num in range(2, 13):  # F2 through F12
            key_name = f"KEY_F{key_num}"
            table[key_name] = make_function_key_handler(key_name)

    _current_display_str = None
    last_placed_col = None  # column the cursor was last placed at; None = must place
    done = False

    while not done:
        # redraw_line() calls echo(), which takes _current_stream_lock itself.
        # The lock is not reentrant, so the redraw must run outside it.
        with _current_stream_lock:
            needs_redraw = _get_input_dirty()
        if needs_redraw:
            redraw_line(
                prompt=prompt,
                buffer=buffer,
                max_len=max_width,
                start_row=start_row,
                start_col=start_col,
                curpos=curpos,
                scroll_offset=scroll_offset,
                max_width=max_width,
                mask=mask,
                insert_mode=_insert_mode,
            )
            with _current_stream_lock:
                _set_input_dirty(False)
            _current_display_str = None
            last_placed_col = None

        display_str = buffer[scroll_offset : scroll_offset + max_width]

        if _current_display_str != display_str:
            # Don't hold lock - echo() manages its own locking internally
            # Holding the lock here would deadlock when echo() tries to acquire it again
            # Blank the text window (not to end of row: a caller may draw a border
            # to the right of the input). Starts where the text starts.
            shown = _field_text(mask, display_str)
            if shown is not None:
                echo(
                    f"{{curpos:{start_row},{text_col}}}{' ' * max_width}",
                    end="",
                    flush=True,
                    wordwrap=False,
                )

                echo(f"{{curpos:{start_row},{text_col}}}", end="")
                echo(shown, end="", flush=True, raw=(mask is None), wordwrap=False)

            _current_display_str = display_str
            last_placed_col = None

        cursor_display_col = text_col + (curpos - scroll_offset)
        # Place the cursor only when the line was redrawn or the cursor moved. Doing it
        # on every wait timeout repositioned the cursor about 65 times a second while the
        # prompt was idle, which stops a mouse drag from selecting in the terminal.
        # An empty mask keeps the cursor at the field's start: nothing is displayed and the cursor does not move.
        if mask != "" and last_placed_col != cursor_display_col:
            echo(f"{{curpos:{start_row},{cursor_display_col}}}", end="", flush=True)
            last_placed_col = cursor_display_col

        burst = _take_paste_burst(insert_tabs=insert_tabs)
        if burst is not None:
            # A paste: insert literal text; a newline ends the entry like Enter.
            text = burst
            rejected = False
            overflow = False
            for c in text:
                if c == "\t" and not insert_tabs:
                    c = " "  # a single-line field has no tab stops: show a space
                if allowed is not None and c != "\n" and c not in allowed:
                    rejected = True  # drop it; beep once below
                    continue
                if len(buffer) < max_len:
                    buffer = buffer[:curpos] + c + buffer[curpos:]
                    curpos += 1
                else:
                    overflow = True  # text past max_len is dropped; beep once below
            if rejected or overflow:
                echo("{BEL}", end="", flush=True)
            _set_input_dirty(True)
            tab_count = 0
            # A paste can move the cursor far past the visible window. Scroll now, as
            # the bottom of the loop does for single keys; `continue` skips that.
            scroll_offset = adjust_scroll_offset(curpos, scroll_offset, max_width)
            continue
        else:
            ch = getch(
                timeout=settings.get("inputstring_getch_timeout_seconds"),
                fire_events=True,
                check_notifications=False,
                dispatch_message_key=False,
            )
        if ch is None:
            continue
        if ch == "KEY_F2" and dispatch_global_message_key():
            _current_display_str = None
            _set_input_dirty(True)
            continue
        if isinstance(ch, str) and ch.startswith("PASTE:"):
            # Bracketed paste: the body goes back on the queue, in order, so the
            # same paste-batch rules apply as for a paste that was not bracketed.
            body = ch[len("PASTE:"):]
            with _input_queue_lock:
                _input_queue.extendleft(reversed(body))
            continue

        if ch == "KEY_TAB" and callable(completer):
            buffer, curpos, scroll_offset, last_matches, tab_count, start_row = (
                handle_tab_manager(
                    buffer,
                    curpos,
                    scroll_offset,
                    max_width,
                    completer,
                    last_matches,
                    tab_count,
                    prompt,
                    max_len,
                    start_row,
                    start_col,
                    **kwargs,
                )
            )
            _current_display_str = None
            # A Tab only updates completion state; it must not reach the insert
            # branch below, which clears last_matches and tab_count. Keep the
            # scroll update that the bottom of the loop normally does.
            scroll_offset = adjust_scroll_offset(curpos, scroll_offset, max_width)
            continue

        # Look the handler up under the lock, but run it outside: handlers write to
        # the terminal (echo takes _current_stream_lock), and the lock is not reentrant.
        with _key_actions_lock:
            handler = _key_actions().get(ch)
        if handler is not None:
            result = handler(buffer, curpos, scroll_offset, max_width)

            if ch == "KEY_ENTER":
                # Enter handler returns 5-tuple; other handlers return 3-tuple
                buffer, curpos, scroll_offset, accepted, need_redraw = result  # type: ignore[assignment]
                if accepted:
                    # NEW: Add non-empty input to history (if enabled)
                    if _history and buffer and buffer.strip():
                        _history.add_entry(buffer)
                    return buffer
                if need_redraw:
                    _current_display_str = None
                continue

            buffer, curpos, scroll_offset = result  # type: ignore[assignment]
            last_matches = []
            tab_count = 0
        else:
                if len(ch) == 1 and allowed is not None and ch not in allowed:
                    echo("{BEL}", end="", flush=True)
                elif len(ch) == 1:
                    if len(buffer) >= max_len and _insert_mode is True:
                        # Full: a key that cannot be inserted beeps (overwrite still fits).
                        echo("{BEL}", end="", flush=True)
                    if len(buffer) < max_len or _insert_mode is False:
                        # NEW: Support insert/overwrite modes
                        if _insert_mode:
                            # INSERT MODE: Insert character, shift rest right
                            buffer = buffer[:curpos] + ch + buffer[curpos:]
                        else:
                            # OVERWRITE MODE: Replace character at cursor
                            if curpos < len(buffer):
                                buffer = buffer[:curpos] + ch + buffer[curpos + 1 :]
                            else:
                                # At end of buffer in overwrite mode, append
                                buffer = buffer + ch
                        curpos += 1
                last_matches = []
                tab_count = 0

        scroll_offset = adjust_scroll_offset(curpos, scroll_offset, max_width)

    return buffer


# ---------------------------------------------------------------------------
# Per-interaction names: read through the current interaction (Phase 3).
#
# `KEY_ACTIONS` is the key table of the interaction in effect. The module-level name
# reads and writes that table, so existing code and tests that use
# `inputstring.KEY_ACTIONS` keep working. `_key_action_saved` is served the same way.
# ---------------------------------------------------------------------------
from ..interaction import install_read_through as _install_read_through  # noqa: E402

_install_read_through(
    __name__,
    {
        "KEY_ACTIONS": "key_actions",
        "_key_action_saved": "key_action_saved",
    },
    getters={
        "KEY_ACTIONS": lambda it: _key_actions_of(it),
        "_key_action_saved": lambda it: _key_action_saved_of(it),
    },
)
