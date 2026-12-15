# bbsengine6 help: a listed help option, the "?" and KEY_F1 keys, and the F1=Help bar

`bbsengine6.help_keys` is the generic help for any menu. A menu supplies its own help callback; nothing here knows a game,
a menu, or its text.

## Surface

- `help_option(callback, *, letter="?", label="Help") -> MenuOption`: a listed menu option. Its action calls
  `callback(**kwargs)` with the menu's keyword arguments. It writes nothing.
- `HELP_KEYS = ("?", "KEY_F1")`: the keys that show help. The menu's read loop passes the same callback as its `help=`,
  so KEY_F1 shows the same text as "?".
- `HELP_FRAGMENT = "F1=Help"`: the bottom bar text. Exact.
- `add_help_fragment(registry=None)` / `remove_help_fragment(registry=None)`: register and remove the fragment on the
  bottom bar. Registering twice is harmless. `registry=None` uses the default bottom bar registry.

## Using it in a menu

    OPTIONS = (..., help_option(townhelp))          # listed in the menu; answers "?"
    add_help_fragment()                             # on entry
    ... read_menu(..., help=townhelp) ...           # KEY_F1 shows the same help
    remove_help_fragment()                          # on exit

## Rules

- The help option is read-only. The callback is the only thing it calls: no ledger row, no stock change, no save, no
  session.
- The option is listed like the menu's other options, so it appears in the menu's key list.
- A menu's help text stays with that menu. The helper does not hold any menu's text.

## Where it is used

- empyre town main: `?` is a listed option; the fragment is on for the whole town visit.
- empyre Iron Works: the shop's `?` and KEY_F1 both run `show_help`; the fragment comes from this module.

Tests: `py/tests/test_help_keys.py`.
