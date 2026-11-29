"""Paging for echoed text: a generator with no terminal I/O, plus the key map the caller uses.

page_lines() yields each line, and a Pause marker at each page boundary. The caller reads a key, maps it with
handle_key(), and sends the action back in with send(). Actions:

  NEXT_PAGE  yield the next page of lines (space)
  NEXT_LINE  yield one more line, then pause again (enter)
  QUIT       stop (q, Q)
  HELP       show the key help and pause again without moving (?, KEY_F1, KEY_HELP)
  IGNORE     nothing happened; pause again (timeouts and other keys)

Keeping the generator free of I/O lets the paging rules be tested without a terminal.
"""

from dataclasses import dataclass

NEXT_PAGE = "next_page"
NEXT_LINE = "next_line"
QUIT = "quit"
HELP = "help"
IGNORE = "ignore"

HELP_TEXT = "space=next page  enter=next line  q=quit  ?=help"

# Keys the pager accepts for help. KEY_HELP and KEY_F1 are both listed because getch() returns KEY_F1 today;
# see handbook/todo/getch-key-help.md.
_HELP_KEYS = {"?", "KEY_F1", "KEY_HELP"}


@dataclass(frozen=True)
class Pause:
    """Marker yielded at a page boundary; the caller answers with an action."""

    line_number: int


def handle_key(key) -> str:
    """Map one key from getch() to a pager action. None (a timeout) and unknown keys are ignored."""
    if key is None:
        return IGNORE
    if key == " ":
        return NEXT_PAGE
    if key == "KEY_ENTER":
        return NEXT_LINE
    if key in ("q", "Q"):
        return QUIT
    if key in _HELP_KEYS:
        return HELP
    return IGNORE


def page_lines(lines, page_size: int):
    """Yield the lines, pausing after every page_size lines. page_size of 0 or less means no paging.

    The budget is how many lines may be shown before the next Pause. A page starts with page_size. NEXT_PAGE gives a
    full page again; NEXT_LINE allows exactly one more line. HELP and IGNORE leave the budget unchanged and ask again.
    QUIT ends the generator.
    """
    if page_size <= 0:
        yield from lines
        return

    budget = page_size
    count = 0
    for line in lines:
        if budget == 0:
            action = yield Pause(count)
            while action in (HELP, IGNORE):
                action = yield Pause(count)
            if action == QUIT:
                return
            budget = page_size if action == NEXT_PAGE else 1
        yield line
        count += 1
        budget -= 1
