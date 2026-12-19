"""Convert Markdown documents into safe bbsengine6 echo markup."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import ClassVar

import markdown


@dataclass(frozen=True)
class MarkdownLine:
    """One laid-out terminal row, with visible cell width and echo markup."""

    markup: str
    cells: int


_STYLE_MARKUP = {
    "bold": "{bold}",
    "italic": "{italic}",
    "strike": "{strike}",
    "code": "{cyan}",
    "codeblock": "{green}",
    "link": "{underline}{cyan}",
    "quote": "{darkgray}",
    "h1": "{bold}{yellow}",
    "h2": "{bold}{cyan}",
    "h3": "{bold}{green}",
    "h4": "{bold}{white}",
    "h5": "{bold}{lightgray}",
    "h6": "{bold}{gray}",
    "tablehead": "{bold}",
    "rule": "{darkgray}",
}

_STYLE_TAGS = {
    "b": ("bold",),
    "strong": ("bold",),
    "i": ("italic",),
    "em": ("italic",),
    "del": ("strike",),
    "s": ("strike",),
    "strike": ("strike",),
    "code": ("code",),
    "h1": ("h1",),
    "h2": ("h2",),
    "h3": ("h3",),
    "h4": ("h4",),
    "h5": ("h5",),
    "h6": ("h6",),
    "blockquote": ("quote",),
    "th": ("tablehead",),
    "a": ("link",),
}


def _char_width(char: str, column: int) -> int:
    if char == "\t":
        return 8 - column % 8
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def _text_width(text: str, start_column: int = 0) -> int:
    column = start_column
    for char in text:
        column += _char_width(char, column)
    return column - start_column


def _escape_echo_text(text: str) -> str:
    """Keep document text literal when the result passes through io.echo()."""
    return text.replace("{", "{{").replace("}", "}}")


class _TerminalMarkdownParser(HTMLParser):
    """Translate the safe, semantic HTML subset emitted by Python-Markdown."""

    _BLOCK_TAGS: ClassVar[set[str]] = {
        "div",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "p",
        "pre",
        "table",
        "thead",
        "tbody",
        "tr",
        "ul",
        "ol",
        "blockquote",
    }
    _INLINE_TAGS: ClassVar[set[str]] = set(_STYLE_TAGS) | {
        "td",
        "sub",
        "sup",
        "span",
    }

    def __init__(self, width: int):
        super().__init__(convert_charrefs=True)
        self.width = max(1, width)
        self.rows: list[list[tuple[str, tuple[str, ...]]]] = [[]]
        self.styles: list[tuple[str, tuple[str, ...]]] = []
        self.lists: list[dict[str, object]] = []
        self.links: list[dict[str, str]] = []
        self.quote_depth = 0
        self.in_pre = 0
        self.in_list_item = 0
        self.cell = 0

    @property
    def row(self) -> list[tuple[str, tuple[str, ...]]]:
        return self.rows[-1]

    @property
    def active_styles(self) -> tuple[str, ...]:
        return tuple(style for _tag, styles in self.styles for style in styles)

    def _append(self, text: str, styles: tuple[str, ...] | None = None) -> None:
        if not text:
            return
        styles = self.active_styles if styles is None else styles
        if self.row and self.row[-1][1] == styles:
            previous, _previous_styles = self.row[-1]
            self.row[-1] = (previous + text, styles)
        else:
            self.row.append((text, styles))
        self.cell += _text_width(text, self.cell)
        if self.links:
            self.links[-1]["text"] += text

    def _break(self, *, force: bool = False) -> None:
        if self.row or force:
            self.rows.append([])
            self.cell = 0

    def _block_start(self) -> None:
        if self.row:
            self._break()

    def _block_end(self) -> None:
        if self.row:
            self._break()
        if self.rows and not self.row and len(self.rows) > 1 and self.rows[-2]:
            self._break(force=True)

    def _ensure_line_prefix(self) -> None:
        if self.row:
            return
        if self.quote_depth:
            self._append("│ " * self.quote_depth)
        if self.in_list_item:
            self._append("  " * len(self.lists))

    def _push_style(self, tag: str, styles: tuple[str, ...]) -> None:
        self.styles.append((tag, styles))

    def _pop_style(self, tag: str) -> None:
        for index in range(len(self.styles) - 1, -1, -1):
            if self.styles[index][0] == tag:
                del self.styles[index]
                return

    def _append_wrapped_text(self, text: str) -> None:
        for part in re.findall(r"\s+|\S+", text):
            if part.isspace():
                if self.cell and self.cell + _text_width(part, self.cell) > self.width:
                    self._break(force=True)
                # Markdown collapses ordinary whitespace; keep code indentation.
                if self.cell == 0 and not self.in_pre:
                    continue
                self._append(part)
                continue

            part_width = _text_width(part)
            if self.cell and self.cell + part_width > self.width:
                self._break(force=True)
            if part_width <= self.width:
                self._append(part)
                continue

            # A single long token has no word boundary; split it into cell-sized
            # chunks so preview rows stay within the pane instead of wrapping
            # the terminal behind the bottom bar.
            chunk = ""
            chunk_width = 0
            for char in part:
                char_width = _char_width(char, chunk_width)
                if chunk and chunk_width + char_width > self.width:
                    self._append(chunk)
                    self._break(force=True)
                    chunk = ""
                    chunk_width = 0
                    char_width = _char_width(char, chunk_width)
                chunk += char
                chunk_width += char_width
            self._append(chunk)

    def _append_text(self, text: str) -> None:
        if not text:
            return
        if self.in_pre:
            pieces = text.split("\n")
            for index, piece in enumerate(pieces):
                if piece:
                    self._append_wrapped_text(piece)
                if index < len(pieces) - 1:
                    self._break(force=True)
            return
        if not text.strip():
            return
        self._append_wrapped_text(re.sub(r"\s+", " ", text))

    def _append_list_prefix(self) -> None:
        if not self.lists:
            return
        entry = self.lists[-1]
        depth = len(self.lists) - 1
        if entry["ordered"]:
            entry["number"] = int(entry["number"]) + 1
            marker = f"{entry['number']}. "
        else:
            marker = "• "
        if self.quote_depth:
            self._append("│ " * self.quote_depth)
        self._append("  " * depth + marker)
        self.in_list_item += 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag in (
            "p",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "ul",
            "ol",
            "pre",
            "table",
            "blockquote",
            "div",
        ):
            self._block_start()

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._push_style(tag, (tag,))
        elif tag in ("td", "th"):
            if self.row:
                self._append(" | ")
            if tag == "th":
                self._push_style(tag, _STYLE_TAGS[tag])
        elif tag in ("strong", "b", "em", "i", "del", "s", "strike", "code", "a"):
            self._push_style(tag, _STYLE_TAGS[tag])
            if tag == "a":
                self.links.append({"href": attributes.get("href") or "", "text": ""})
        elif tag == "pre":
            self.in_pre += 1
            self._push_style(tag, ("codeblock",))
        elif tag == "blockquote":
            self.quote_depth += 1
            self._push_style(tag, ("quote",))
        elif tag in ("ul", "ol"):
            self.lists.append({"ordered": tag == "ol", "number": 0})
        elif tag == "li":
            if self.row:
                self._break()
            self._append_list_prefix()
        elif tag == "br":
            self._break(force=True)
        elif tag == "hr":
            if self.row:
                self._break()
            self._push_style(tag, ("rule",))
            self._append("─" * min(self.width, 32))
            self._pop_style(tag)
            self._break()
        elif tag == "img":
            alt = attributes.get("alt") or "image"
            self._append(f"[Image: {alt}]")
        elif tag in ("tr",):
            if self.row:
                self._break()
        elif tag in ("sub", "sup", "span"):
            # These tags are structural/style wrappers in Python-Markdown output;
            # their text remains visible without honoring arbitrary HTML styles.
            return
        elif tag not in self._BLOCK_TAGS and tag not in self._INLINE_TAGS:
            self._append_text(self.get_starttag_text() or f"<{tag}>")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"br", "hr", "img"}:
            return
        if tag in _STYLE_TAGS or tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._pop_style(tag)
            if tag == "a" and self.links:
                link = self.links.pop()
                href = link["href"]
                if href and href != link["text"]:
                    self._append(f" ({href})")
        if tag == "pre" and self.in_pre:
            self.in_pre -= 1
        elif tag == "blockquote" and self.quote_depth:
            self.quote_depth -= 1
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        elif tag == "li":
            self.in_list_item = max(0, self.in_list_item - 1)
            if self.row:
                self._break()

        if tag in self._BLOCK_TAGS and tag not in ("tr", "thead", "tbody"):
            self._block_end()
        elif tag not in self._INLINE_TAGS and tag not in self._BLOCK_TAGS:
            self._append_text(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        self._append_text(data)

    def finish(self) -> list[MarkdownLine]:
        while self.rows and not self.rows[-1]:
            self.rows.pop()
        if not self.rows:
            self.rows = [[]]
        result: list[MarkdownLine] = []
        for row in self.rows:
            column = 0
            for text, _styles in row:
                column += _text_width(text, column)
            result.append(MarkdownLine(markup=_row_markup(row), cells=column))
        return result


def _row_markup(row: list[tuple[str, tuple[str, ...]]]) -> str:
    output: list[str] = []
    active_styles: tuple[str, ...] = ()
    for text, styles in row:
        if styles != active_styles:
            if active_styles:
                output.append("{/all}")
            for style in styles:
                output.append(_STYLE_MARKUP[style])
            active_styles = styles
        output.append(text.replace("{", "{{").replace("}", "}}"))
    if active_styles:
        output.append("{/all}")
    return "".join(output)


def markdown_to_echo_lines(text: str, width: int | None = None) -> list[MarkdownLine]:
    """Parse Markdown and return safe, terminal-wrapped echo-markup rows."""
    if width is None:
        from . import terminal

        width = terminal.width()
    html_text = markdown.markdown(text, extensions=["extra"])
    parser = _TerminalMarkdownParser(width=max(1, width))
    parser.feed(html_text)
    parser.close()
    return parser.finish()


def markdown_to_echo_markup(text: str, width: int | None = None) -> str:
    """Return a complete Markdown document as safe bbsengine6 echo markup."""
    return "\n".join(line.markup for line in markdown_to_echo_lines(text, width=width))
