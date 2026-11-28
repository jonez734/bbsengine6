# Tab completion for moniker prompts (console and empyre)

## Goal

Tab completes an existing moniker at the console's moniker prompts and at empyre's player prompts.

## Shared piece

`bbsengine6/io/completemoniker.py`: a callable completer that follows `inputstring`'s contract
(`completer(word, **kwargs)` returns a list). It takes a table and a list of columns, and matches
prefixes with `select distinct ... where col like %s order by col`. Identifiers go through
`psycopg.sql.Identifier`. Columns are citext, so matching is case-insensitive.

## Not reused

- `inputstring.Completer`: the base contract, unchanged.
- `io/inputcompleter.py`: readline-style, for zoidoffice; unchanged.
- empyre `completePlayerName`: readline-style `complete(text, state)`, which `inputstring` never calls,
  and it selects a `name` column that `empyre.player` does not have. Replaced.

## Console prompts (`bbsengine6/console/member.py`)

- line ~349, `moniker:` when editing a member: `completemoniker("engine.__member", ["moniker"])`.
- line ~663, `loginid or moniker:` when editing a member: `completemoniker("engine.__member", ["loginid", "moniker"])`.

Both keep `completerdelims=""`.

## Empyre prompts

- `inputplayermoniker` (player.py): `completemoniker("empyre.player", ["moniker"])`, verifies the player exists.
- `inputplayername` becomes a thin alias for `inputplayermoniker`. Remove the alias once nothing refers to it.
- The sysop status prompt uses `inputplayermoniker`.

## Steps (test first)

- [ ] Tests for `completemoniker`: prefix match, empty word lists all, no match returns [], multi-column
      distinct, identifiers quoted through `sql`.
- [ ] Implement `completemoniker`.
- [ ] Wire the two console prompts.
- [ ] Add `inputplayermoniker`; make `inputplayername` a thin alias; remove `completePlayerName`.
- [ ] Update empyre callers and tests to `inputplayermoniker`.
- [ ] Tests that each prompt passes a completer.
- [ ] Full bbsengine6 and empyre suites, compared with baseline.
- [ ] Commit both repos, bump pointers.
- [ ] Later: remove the `inputplayername` alias.
