"""Command-line entry point for the standalone editor."""

from __future__ import annotations

import argparse

from bbsengine6 import bottombar

from . import run as run_editor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Terminal text editor")
    parser.add_argument("filepath", nargs="?", help="File to edit (optional)")
    parser.add_argument(
        "--mode",
        choices=("visual", "line"),
        default="visual",
        help="Editor mode (default: visual)",
    )
    parsed = parser.parse_args(argv)
    editor_args = argparse.Namespace(debug=False)
    try:
        result = run_editor(
            editor_args,
            moniker="",
            mode=parsed.mode,
            filepath=parsed.filepath,
            standalone=True,
        )
    finally:
        bottombar.shutdown()
    return 0 if result is not None else 1
