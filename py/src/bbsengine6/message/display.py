"""Display a stored message on a terminal, through io.echo.

A message keeps its ``template`` (with ``{var:<name>}`` placeholders) and its ``template_vars`` (the values for those
placeholders, with each game's prefix, for example ``empyre.attackermoniker``). ``show`` sets the variables with
``io.setvar``, echoes the template so io expands the placeholders and colour codes, then puts back what was there
before. A message with no template is shown as its content.

Any game can use this. Clients that cannot run io receive the template and variables and render them themselves.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional


def _echo_default(text: str, **kwargs) -> Any:
    # bbsengine6.io re-exports the echo() function under the same name as its module, so the function is reached
    # through the module path to get the echo function itself.
    import importlib

    return importlib.import_module("bbsengine6.io.echo").echo(text, **kwargs)


def show(message: Dict[str, Any], echo: Optional[Callable[..., Any]] = None) -> None:
    """Show ``message`` on the current terminal.

    Each ``template_vars`` entry is set with io.setvar for the duration of the echo, and the previous value (or no
    value) is restored afterwards, even if echo raises. Variables a caller set before show are left as they were.
    """
    import importlib

    io_echo = importlib.import_module("bbsengine6.io.echo")
    out = _echo_default if echo is None else echo
    template = message.get("template")
    if not template:
        out(message.get("content") or "")
        return

    variables: Dict[str, Any] = dict(message.get("template_vars") or {})
    previous = {name: io_echo.getvar(name) for name in variables}
    try:
        for name, value in variables.items():
            io_echo.setvar(name, value)
        out(template)
    finally:
        for name, value in previous.items():
            io_echo.setvar(name, value)
