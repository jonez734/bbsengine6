# bbsengine6.menu_next — menu options, command entry, and visibility

## Status

Implemented in bbsengine6. `menu_next` holds the menu-option layer: `MenuOption`, the
visibility filter `visible_options`, and `read_menu` with line, key, and listbox modes. A menu is a
`Registry` of `MenuOption`s. There is no process-wide menu registry.

- `bbsengine6/py/src/bbsengine6/menu_next/options.py` — `MenuOption`.
- `bbsengine6/py/src/bbsengine6/menu_next/visibility.py` — `visible_options`, `menu_entries`.
- `bbsengine6/py/src/bbsengine6/menu_next/read.py` — `read_menu`, `Choice`.
- `bbsengine6/py/src/bbsengine6/registry.py` — the generic `Registry` the menus are built on.
- `bbsengine6/py/src/bbsengine6/io/echo.py` — the `menu.item.enabled` / `menu.item.disabled` skin keys.

The casino client menu (`casino/src/casino/client/menu.py`) and Empyre menus consume `menu_next`.
Empyre's Ship action menu uses listbox mode. Remaining consumer work is tracked in
[`handbook/todo/menu_next.md`](../todo/menu_next.md).

## Design

### `Registry`

`bbsengine6.registry.Registry` is a thread-safe container of items, grouped by an optional scope.
It holds no visibility, tier, or letter rules; the caller supplies those.

- `add(key, item, scope=None)` — store an item. Adding an existing key in the same scope replaces it
  in place.
- `remove(key, scope=None)` — drop an item. Raises `KeyError` if absent.
- `get(key, scope=None, default=None)`.
- `items(scope=None)` — one scope's items, in insertion order. `items(all_scopes=True)` returns
  every item, scopes in sorted order (unscoped first).
- `keys(scope=None)`, `scopes()`, `clear()`, `len()`, and `in`.

`items()` and `keys()` return fresh lists. Each registry is independent; two menus share no state.

### `MenuOption`

A frozen dataclass describing one menu entry. Fields:

| Field | Default | Meaning |
|---|---|---|
| `letter` | (required) | The stored key. `read_menu` returns it as `Choice.key`. |
| `label` | (required) | Help and prompt text. |
| `module_path` | `None` | The module the entry dispatches to. With `op`, it is checked by `check`. |
| `requires_seated` | `False` | Shown only when `state.current_table_moniker` is set. |
| `allowed_game_types` | `None` | With `requires_seated`, shown only at a table whose game type is in the set. |
| `hide_if_seated_type` | `None` | Hidden while seated at a table whose game type is in the set. |
| `requires_connected` | `False` | Shown only when `state.connected` is truthy. |
| `aliases` | `()` | Other typed names for this entry. |
| `alias_subcommand` | `None` | Maps an alias to a subcommand name, so the alias runs that subcommand. |
| `parser` | `None` | `argparse.ArgumentParser` from the owning command's `buildargs()`. `None` means no arguments. |
| `sysop_only` | `False` | Shown only when `state.is_sysop` is truthy. |
| `op` | `None` | The access operation passed to the owning module's `access()`. |
| `subcommands` | `None` | Mapping of subcommand name to `MenuOption`. Each carries its own gates. |

`parser`, `alias_subcommand`, and `subcommands` are excluded from equality and hashing. The new
fields are optional and come after the original ones, so existing positional construction still
works.

### `visible_options`

`visible_options(spec, state, check=None) -> list[MenuOption]` filters `MenuOption`s against a
duck-typed player state. It reads `current_table_moniker`, `current_table_game_type`, `connected`,
and `is_sysop`. Missing attributes count as false or `None`.

Gates, in order. Any failing gate hides the option:

1. `sysop_only` — hidden unless `state.is_sysop`.
2. `requires_seated` — hidden unless seated.
3. `requires_seated` with `allowed_game_types` — hidden unless the table's game type is in the set.
4. `hide_if_seated_type` — hidden while seated at a matching table.
5. `requires_connected` — hidden unless connected.
6. `check` — when `check` is given and the option has both `module_path` and `op`, the option is
   shown only when `check(module_path, op)` returns exactly `True`. `False`, `None`, and an
   exception all hide it.

`menu_entries(options, state, check=None)` returns `(option, enabled)` pairs for every option.
Help screens use it to show disabled entries dimmed with `menu.item.disabled`.

`visible_options` is pure: it does not import `bbsengine6.util` or `bbsengine6.database`.

### `read_menu`

`read_menu(prompt, spec, *, state=None, check=None, default="", help=None, reader=None, mode="line",
protected=("X", "Q"), listbox_args=None, listbox_title="Menu", drawborder=True,
drawshadow=False, shadow_offset=(-1, 1)) -> Choice` reads a command line,
one key, or a selection from the shared Listbox in line, key, and listbox modes respectively.

In line mode, the line is read with `reader`, which is called with the same keyword arguments as
`io.inputstring` (`verify`, `completer`, `help`). It defaults to `io.inputstring`. A hosting program
passes its own reader so the menu reads through its terminal. Key mode accepts an
`io.inputchoice`-shaped reader. Listbox mode uses `bbsengine6.listbox.Listbox` and does not use
`reader`.

Resolution:

- The first word selects an entry. It matches the stored key or an alias, case-insensitively, and
  only enabled entries are indexed.
- An alias listed in `alias_subcommand` selects its subcommand. With `alias_subcommand={"hit": "hit"}`
  on the `g` entry, `hit` means `g hit`. Every word typed after the alias is an argument.
- Otherwise, for an entry with `subcommands`, the next word selects an enabled subcommand. Its
  remaining words are arguments.
- Arguments go to the selected subcommand's `parser` if it has one, otherwise to the entry's
  `parser`. An entry or subcommand without a parser rejects extra words.

Input rules:

- An invalid line beeps and re-prompts. This is `inputstring`'s `verify` behavior. A line is
  invalid when the key or subcommand is unknown or disabled, the quoting is unbalanced, the
  parser rejects the arguments, or extra words follow a parser-less entry.
- A parser that calls `sys.exit` is caught, so a bad argument never ends the session.
- An empty line returns `default` when one is given in line mode. `default` must be a key in the menu, or
  `read_menu` raises `ValueError`.
- An alias resolves to its key only when the alias is listed on the entry. Exit aliases follow the
  protected-exit rule in [Key mode](#key-mode): `Q` is an alias of the protected `X` only when `X`
  is protected. A spec that defines `Q` as its own entry, while `X` is protected, is refused.

Completion (`Tab`) offers the enabled keys and aliases for the first word. After an entry with
subcommands and a space, it offers that entry's enabled subcommand names.

`Choice(key, args=None, subcommand=None, result=None)`:

- `key` — the canonical stored key. An alias is never returned. In key and listbox modes it is uppercase.
- `subcommand` — the subcommand name, or `None`.
- `args` — the parsed `argparse.Namespace`, or `None` when no parser applies.
- `result` — in key or listbox mode, the value the matched entry's `action` returned, or `None` when
  it has no action. Line mode always leaves it `None`.

Dispatch (for example, sending `bet` to `game bet` or `poker bet`) is the caller's job. It uses
`key`, `subcommand`, and the seated table's game type.

### Key mode

`read_menu(..., mode="key")` reads one key instead of a line. It is for single-key menus, the
same interaction as `io.inputchoice`, so casino and zoidoffice menus can use it.

- The key is read through `reader`, called as `reader(prompt, options, default, help=...)`, the same
  call shape as `io.inputchoice`. The default reader is `io.inputchoice`. `menu_next` does not
  otherwise touch the terminal.
- Keys are uppercased, as `inputchoice` does. Option letters are matched case-insensitively, and
  `Choice.key` is uppercase in key mode. `default` is uppercased too.
- Enter alone returns `default`. An unmatched key rings `{bell}` and reads again.
- A matched option's `action` runs with the player `state`, and its return value is
  `Choice.result`. An option with no `action` returns `result=None`. An exception from `action`
  propagates to the caller.
- Options with `subcommands` are not offered in key mode, because one key cannot carry a verb.
  A key that names one is refused like an unmatched key.
- Line mode is unchanged, and returns lowercase keys.

**Protected exits.** `X` and `Q` are always protected in key mode. A menu may add protected keys with its own
tuple, but cannot remove `X` or `Q`: a caller passing `protected=("Q",)` still has `X` protected. An option
other than the exit may not take `X` or `Q`.
A protected key is owned by its option, and no other option may use it:

- the spec must define the protected option, or `read_menu` raises `ValueError` at build time;
- `X` is the exit. `Q` must resolve to it, as an alias. A separate `Q` option is refused;
- a protected option is never hidden by `visible_options` gating (`requires_*`, `sysop_only`), so
  the exit is always selectable.

```python
ROOT = (
    MenuOption(letter="B", label="Blackjack", action=lambda args: blackjack(args)),
    MenuOption(letter="S", label="Stats", action=lambda args: stats(args)),
    MenuOption(letter="X", label="Exit", aliases=("Q",), action=lambda args: None),
)
choice = read_menu("casino [BSXQ]: ", ROOT, state=args, mode="key", default="X",
                   reader=io.inputchoice)
```

### Listbox mode

`read_menu(..., mode="listbox")` presents the visible options using the shared
`bbsengine6.listbox.Listbox` widget. Each row displays the option key and label (for example,
`[L] Load`). The user can move with the Listbox navigation keys and select with Enter. A one-letter
option key or alias also selects that option immediately; longer aliases remain available through
the list.

- `listbox_title` supplies the Listbox title. `listbox_args` supplies the host's args object; when
  omitted, `state.args` is used if present, otherwise a quiet default Namespace is passed.
- `drawborder` controls the frame and defaults to `True`. `drawshadow` defaults to `False` and is independent of the
  frame. `shadow_offset` defaults to `(-1, 1)` and accepts one-cell components from -1 to 1.
- The shadow reads the `shadowcolor` echo variable (default `#000000`). `drawshadow=True` reserves rows for its offset so
  the box and prompt do not clip. With the default `(-1, +1)` offset, the upper-left shadow cell is left clear; the
  bottom shadow spans the frame width, shifted one cell left, leaving one lower-right offset cell before outer padding.
- `default` must name a visible key or alias. Escape and the reserved `X`/`x` shortcuts select that
  default; without a default they return `Choice("")`. Enter selects the currently highlighted row.
- `visible_options` is applied before building the list, so gated options are absent from both rows
  and direct key shortcuts.
- Listbox rows represent action choices only; options with parsers or subcommands are refused because
  a listbox selection cannot provide command arguments or choose a nested verb.
- The selected option's `action` runs with `state`. Its return value is `Choice.result`, and the
  optional `refused`/`reason_for` callbacks are honored as in key mode.
- `help`, when callable, is bound to F1 and `?`; the Listbox is redrawn after the help callback returns. The caller can advertise these keys in its bottombar without adding a Help row to the Listbox.

The Ship action menu in Empyre is the reference consumer. It enables `drawshadow=True` with the default left/bottom
offset. Its X row remains in the list for arrow/Enter selection, Q is a direct alias, and Escape or X maps to the declared
X default action.

### Building a menu from a host's commands

`menu_next` does not hold a menu of its own. A host builds the `MenuOption` spec each time it
reads, from the commands it owns, so the menu and the host's dispatch share one source.

`letteredolive`'s `shell` is the reference host. It keeps its commands in a `ShellCommands`
instance (`shell/lib.py`), a `Registry` under one scope, seeded from the packaged
`shell/data/commands.json`. `shell/menus.py:build_spec(commands)` turns each active entry into a
`MenuOption`, skipping disabled entries and adding `logout`, `exit`, and `version` by name. The
host then calls `read_menu(prompt, menus.build_spec(commands), state=..., check=...)`.

Because the spec is rebuilt from the instance on every read, a command added at runtime appears
in the menu on the next read, and a removed one leaves it. Two instances give two menus.

**Help (F1).** `help=` may be a callable as well as a string. A host passes one that rebuilds its
help text from the same spec and gate the menu uses, so F1 lists exactly the entries the user can
pick and reflects changes made since the menu was built. `letteredolive` does this in
`shell/menus.py:help_text`.

### Skin keys

`menu.item.enabled` and `menu.item.disabled` style help entries. They use the same values as
`listbox.item.normal` and `listbox.item.disabled`, so a menu and a listbox look alike:

| Key | Value |
|---|---|
| `menu.item.enabled` | `{white}` |
| `menu.item.disabled` | `{darkgray}` |

## Removed API

The first version of `menu_next` held a global registry in the module. It is gone. Callers should
not use these names:

| Removed | Replacement |
|---|---|
| `register_menu_options(registrar, *options)` | `registry.add(letter, option, scope=registrar)` |
| `registered_options(name=None)` | `registry.items(scope)` or `registry.items(all_scopes=True)` |
| `clear_registry()` | a new `Registry()` per menu |
| `bbsengine6/menu_next/registry.py` | `bbsengine6.registry.Registry` |

The removal was made without compatibility wrappers.

## Scoping

A registrar name is the scope. Convention, by owner:

- game modules: `casino.blackjack`, `casino.poker`, …
- command hubs: `casino.commands.game` (shared seat-gated operations)
- core casino: `casino.core`, `casino.lib`

The same letter may appear in two scopes; each scope is its own namespace.

## Tests

- `bbsengine6/py/tests/test_registry.py` — the generic container.
- `bbsengine6/py/tests/test_menu_next_registry.py` — menus held in a `Registry`.
- `bbsengine6/py/tests/test_menu_next_visibility.py` — `visible_options`, `sysop_only`, `check`,
  `menu_entries`.
- `bbsengine6/py/tests/test_menu_next_read.py` — `read_menu`: aliases, alias subcommands, parser
  success and failure, extra words, subcommand gating, completion, `default`, and the `check` gate.
- `bbsengine6/py/tests/test_menu_next_listbox.py` — listbox selection, aliases, cancellation/default,
  and visibility filtering.
- `bbsengine6/py/tests/test_echo_menu_item_skin.py` — the `menu.item.*` skin keys.

## See also

- [`channel.md`](channel.md) — the channels a menu may announce to.
- [`../todo/menu_next.md`](../todo/menu_next.md) — remaining work.
