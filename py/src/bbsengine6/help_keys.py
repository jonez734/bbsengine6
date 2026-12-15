"""Help for any menu: a listed help option, the "?" and KEY_F1 keys, and the F1=Help bottom bar fragment.

Generic: a menu supplies its own help callback. Nothing here knows a game, a menu, or its text. Paste into a module with
three steps:

    from bbsengine6.help_keys import help_option, add_help_fragment, remove_help_fragment

    OPTIONS = (..., help_option(townhelp))                 # listed in the menu, answers "?"
    add_help_fragment(); ...; remove_help_fragment()       # on entry and on exit

The menu's read loop passes the same callback as its help=, so KEY_F1 shows the same help as "?".

Help is read-only: the callback is the only thing these helpers call. They write no ledger row, change no state, and
open no session.
"""

from typing import Any, Callable, Optional

from .menu_next.options import MenuOption

HELP_KEY = "?"
HELP_KEYS = ("?", "KEY_F1")
HELP_LABEL = "Help"
HELP_FRAGMENT = "F1=Help"


def help_option(callback: Callable[..., Any], *, letter: str = HELP_KEY, label: str = HELP_LABEL) -> MenuOption:
    """A listed menu option that shows the menu's help. ``callback(**kwargs)`` does the showing.

    ``action`` is called as ``action(args, **kwargs)``; the callback receives the same keyword arguments, so a menu's
    help can read the player or the connection, and nothing is written.
    """

    def action(args: Any, **kwargs: Any) -> None:
        callback(**kwargs)

    return MenuOption(letter=letter, label=label, action=action)


def add_help_fragment(registry: Optional[Any] = None) -> None:
    """Show F1=Help on the bottom bar. Registering it twice is harmless."""
    _target(registry).register(HELP_FRAGMENT)


def remove_help_fragment(registry: Optional[Any] = None) -> None:
    """Take F1=Help off the bottom bar when the menu exits."""
    _target(registry).unregister(HELP_FRAGMENT)


def _target(registry: Optional[Any]) -> Any:
    # An empty registry is falsy (__len__ is 0), so test for None rather than using "or".
    if registry is not None:
        return registry
    from .bottombar import default_registry

    return default_registry()
