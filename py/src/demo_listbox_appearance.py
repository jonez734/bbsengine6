"""Demonstrate listbox borders, shadows, and multi-column navigation."""

import argparse
from math import ceil

from bbsengine6 import bottombar, io, listbox
from bbsengine6.listbox import Listbox, ListboxItem

PHONETIC_ALPHABET = [
    "Alfa",
    "Bravo",
    "Charlie",
    "Delta",
    "Echo",
    "Foxtrot",
    "Golf",
    "Hotel",
    "India",
    "Juliett",
    "Kilo",
    "Lima",
    "Mike",
    "November",
    "Oscar",
    "Papa",
    "Quebec",
    "Romeo",
    "Sierra",
    "Tango",
    "Uniform",
    "Victor",
    "Whiskey",
    "X-ray",
    "Yankee",
    "Zulu",
]


def buildargs():
    parser = argparse.ArgumentParser("demo_listbox_appearance")
    parser.add_argument("--debug", action="store_true", dest="debug")
    return parser


def _show_result(label: str, result) -> None:
    if result.status == "selected" and result.item is not None:
        io.echo(f"{label}: selected {result.item.content}")
    elif result.status == "cancelled":
        io.echo(f"{label}: cancelled")
    elif result.status == "noitems":
        io.echo(f"{label}: no items")


def _show_appearance_variant(args, title: str, *, drawborder: bool, drawshadow: bool):
    items = [
        ListboxItem(content=name, pk=name)
        for name in ("Alfa", "Bravo", "Charlie", "Delta", "Echo")
    ]
    listbox = Listbox(
        args,
        title=title,
        items=items,
        itemsperpage=len(items),
        drawborder=drawborder,
        drawshadow=drawshadow,
    )
    result = listbox.run("select an item (Esc to continue): ")
    _show_result(title, result)


def build_itemheight_listbox(args):
    items = [
        ListboxItem(content="Alfa\nNATO code word: A", pk="Alfa"),
        ListboxItem(content="Bravo\nNATO code word: B", pk="Bravo"),
        ListboxItem(content="Charlie\nNATO code word: C", pk="Charlie"),
        ListboxItem(content="Delta\nNATO code word: D", pk="Delta"),
    ]
    return Listbox(
        args,
        title="Listbox itemheight=2",
        items=items,
        itemsperpage=len(items),
        itemheight=2,
        drawborder=True,
        drawshadow=True,
    )


def build_phonetic_listbox(args):
    phonetic_items = [
        ListboxItem(content=f"{index + 1:02d}. {word}", pk=word)
        for index, word in enumerate(PHONETIC_ALPHABET)
    ]
    options = {
        "title": "NATO Phonetic Alphabet (auto columns)",
        "items": phonetic_items,
        "columns": "auto",
        "drawborder": True,
        "drawshadow": True,
    }

    # Listbox's auto column sizing reads the current terminal.width(). Probe
    # with one row to determine the available columns, then balance rows so
    # the alphabet fits those columns without leaving whole columns empty.
    sizing_probe = Listbox(args, itemsperpage=1, **options)
    itemsperpage = ceil(len(phonetic_items) / sizing_probe.columns)
    return Listbox(args, itemsperpage=itemsperpage, **options)


def main(args):
    bottombar.init(args)
    listbox.init()
    io.setvar("listbox.outercolor", "{green}")
    io.setvar("shadowcolor", "{darkgreen}")

    variants = [
        ("Border + shadow", True, True),
        ("Border, no shadow", True, False),
        ("No border + shadow", False, True),
        ("No border, no shadow", False, False),
    ]
    for title, drawborder, drawshadow in variants:
        _show_appearance_variant(
            args, title, drawborder=drawborder, drawshadow=drawshadow
        )

    io.echo("Two-row items: each item should occupy exactly two terminal rows")
    result = build_itemheight_listbox(args).run("choose an item (Esc to continue): ")
    _show_result("Itemheight 2", result)

    io.echo("Multi-column listbox: use arrows, Home/End, PgUp/PgDn, Enter or Esc")
    phonetic_listbox = build_phonetic_listbox(args)
    result = phonetic_listbox.run("choose a code word: ")
    _show_result("Phonetic alphabet", result)


if __name__ == "__main__":
    parser = buildargs()
    args = parser.parse_args()

    try:
        main(args)
    except KeyboardInterrupt:
        io.echo("{/all}{restorecursor}*INTR*")
    except EOFError:
        io.echo("{/all}{restorecursor}*EOF*")
    finally:
        bottombar.shutdown()
