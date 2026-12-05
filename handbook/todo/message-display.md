# Message display and frontend adapters

Status: `message.show` is built (`py/src/bbsengine6/message/display.py`). Frontend adapters are planned, not built.

## Built

- `message.show(message, echo=None)`: sets each `template_vars` entry with `io.setvar`, echoes the `template` through
  `io.echo` so io expands `{var:...}` and colour codes, then restores the previous values, even on error. A message
  with no template is shown as its content. Tests: `py/tests/test_message_show.py`.

## Planned: a neutral segment format

Terminal, Tk and any later client must agree on what a message means. So the parsing lives in bbsengine6, and each
frontend only draws segments.

- `message.render(message, viewer) -> list[Segment]`. The viewer is passed in, so reserved names (for example
  `currentmoniker`, the reader's own moniker) are filled from the viewer, never guessed by the sender.
- A `Segment` has `text` and `classes`, a set drawn from the command classes in `io/filter.py` (COLOUR, ATTR, and so on).
  Cursor, screen and layout commands are dropped by the segment step, because no frontend draws them.
- The reply block: `reply` carries `required`, `options` (key, label, aliases) and `free_text`. Options are data.
  Neither frontend hard-codes yes or no.

## Planned: terminal adapter

- Turns segments into `io.echo` calls. Uses the same `{var:...}` expansion as `show`.
- Prompts for a reply key from `reply.options` and free text when allowed.

## Planned: Tk adapter (separate client)

- A separate Tk client that talks to bed. It opens its own bed session, like the terminal does, so the server enforces
  "you may only reply as yourself".
- Turns segments into `tk.Text` inserts. Bold, italic, underline, strikethrough and custom colours map to Text tags.
  Colour and attribute classes are drawn; the rest are dropped by the segment step.
- Renders `reply.options` as buttons. A button press and a typed key both send the same bed `message_reply`, so the
  stored row is identical either way.

## Not in scope yet

- The Tk client itself, its layout and its login flow.
- Web or other clients. The same segments and wire op serve them.

## Open

- Whether `render` should also carry the raw `template_vars` for clients that prefer to render themselves.
