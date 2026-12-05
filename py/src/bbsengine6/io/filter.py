"""Command classes and a generic output filter for io text.

Every io command belongs to one class. ``strip(text, classes)`` tokenizes text with the echo tokenizer and drops the
tokens whose class is listed, keeping everything else: words, whitespace, layout that is not listed, and any command
with no class (an unknown command is never silently dropped).

Classes are removed as a whole, for both forms of a command (the ``COMMAND`` token and the ``F6`` token kind).
"""

from __future__ import annotations

from typing import Iterable, Optional

COLOUR = "COLOUR"
ATTR = "ATTR"
CURSOR = "CURSOR"
SCREEN = "SCREEN"
LAYOUT = "LAYOUT"
RUNTIME = "RUNTIME"
ACS = "ACS"
EMOJI = "EMOJI"

ALL_CLASSES = frozenset({COLOUR, ATTR, CURSOR, SCREEN, LAYOUT, RUNTIME, ACS, EMOJI})

# Default for plain-text fallbacks (search, debugging). Layout and runtime are not listed: {f6} keeps wrapping, and
# {var:...} is resolved before a fallback is built. Emoji names stay so search can find them.
PLAIN_TEXT_CLASSES = frozenset({COLOUR, ATTR, CURSOR, SCREEN, ACS})

# Named colours: any command with the colour name is COLOUR. Attribute names are looked up in ANSI_ATTRS instead.
_COLOUR_NAMES = frozenset(
    {
        "black", "white", "red", "green", "blue", "yellow", "cyan", "magenta", "gray", "grey", "orange", "pink",
        "lightgray", "lightgrey", "darkgray", "darkgrey", "darkgreen", "lightblue", "lightgreen", "lightred",
        "brown", "purple",
    }
)

_COMMAND_CLASS = {
    # cursor
    "cuu": CURSOR, "cud": CURSOR, "cuf": CURSOR, "cub": CURSOR, "curpos": CURSOR, "cha": CURSOR,
    "decsc": CURSOR, "decrc": CURSOR,
    # screen
    "ed": SCREEN, "elo": SCREEN, "decstbm": SCREEN, "decdhl": SCREEN, "bel": SCREEN,
    # attributes
    "attr": ATTR,
    # colour and reset
    "rgb": COLOUR, "reset": COLOUR, "slashfgcolor": COLOUR, "slashbgcolor": COLOUR, "slashall": COLOUR,
    # layout
    "f6": LAYOUT, "indent": LAYOUT, "literalopen": LAYOUT, "literalclose": LAYOUT,
    # runtime
    "var": RUNTIME,
    # ACS (box drawing)
    "acs": ACS,
}


def command_class(name: Optional[str]) -> Optional[str]:
    """The class of a command name, or None for an unknown command.

    Names are compared without a leading slash for attributes (``/bold`` is ATTR), and case-insensitively.
    """
    if not name:
        return None
    key = name.lower()
    if key in _COMMAND_CLASS:
        return _COMMAND_CLASS[key]
    if key in _COLOUR_NAMES or key.lstrip("/") in _COLOUR_NAMES:
        return COLOUR
    if key == "/all":
        # {/all} resets colour and attributes; it is a colour command (see the class table).
        return COLOUR
    bare = key[1:] if key.startswith("/") else key
    from .echo import ANSI_ATTRS, _ATTR_CLOSE_ALIASES

    if bare in ANSI_ATTRS or bare in _ATTR_CLOSE_ALIASES:
        return ATTR
    return None


def _token_class(token) -> Optional[str]:
    """The class of a token. ``F6`` is LAYOUT, ``ACS_ON``/``ACS_OFF`` are ACS, ``EMOJI`` is EMOJI, and a ``COMMAND``
    token is classed by its name. Words, whitespace and any other kind have no class and are kept."""
    kind = token.kind
    if kind == "F6":
        return LAYOUT
    if kind in ("ACS_ON", "ACS_OFF", "ACS_CHAR"):
        return ACS
    if kind == "EMOJI":
        return EMOJI
    if kind == "ATTR":
        # Attribute tokens ({bold}, {/bold}) are ATTR, whatever the form.
        return ATTR
    if kind == "COLOR":
        # Colour tokens ({/all}, {/fgcolor}) are COLOUR.
        return COLOUR
    if kind == "COMMAND":
        return command_class(token.value)
    return None


def strip(text: str, classes: Iterable[str]) -> str:
    """Return ``text`` with every token whose class is in ``classes`` removed. Everything else is kept as written.

    The result is built from source spans, so whitespace, words and unknown runs are copied exactly as typed.
    """
    from .echo import tokenize

    if text is None:
        return ""
    listed = frozenset(classes)
    out = []
    covered_until = 0
    for token in tokenize(text):
        # Terminal-state tokens (for example an ACS_OFF that the tokenizer emits because a previous call left ACS on)
        # are not source text. They share a span with the source they follow, so they are skipped here. Each source
        # span is emitted once, in order.
        if token.kind in ("ACS_OFF", "ACS_ON") and token.raw is None and token.value is None:
            continue
        start, end = token.span if token.span is not None else (covered_until, covered_until)
        if end <= covered_until:
            continue
        if _token_class(token) in listed:
            covered_until = max(covered_until, end)
            continue
        out.append(text[max(start, covered_until):end])
        covered_until = max(covered_until, end)
    return "".join(out)
