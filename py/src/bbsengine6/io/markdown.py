"""Convert Markdown documents into safe bbsengine6 echo markup."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import ClassVar

from . import terminal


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

_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_UNORDERED_RE = re.compile(r"^\s{0,3}([-+*])\s+(.*)$")
_ORDERED_RE = re.compile(r"^\s{0,3}(\d+)[.)]\s+(.*)$")
_RAW_HTML_BLOCK_RE = re.compile(r"^\s*</?[A-Za-z][^>]*>\s*$")
_INLINE_HTML_RE = re.compile(r"</?[A-Za-z][^>]*>")
_TABLE_CELL_SEPARATOR_RE = re.compile(r"^\s*:?-{3,}:?\s*$")


def _find_unescaped(text: str, marker: str, start: int) -> int:
    position = start
    while True:
        position = text.find(marker, position)
        if position < 0:
            return -1
        backslashes = 0
        cursor = position - 1
        while cursor >= 0 and text[cursor] == "\\":
            backslashes += 1
            cursor -= 1
        if backslashes % 2 == 0:
            return position
        position += len(marker)


def _inline_markdown(text: str) -> str:
    """Translate common inline Markdown to a small, escaped HTML subset."""
    output: list[str] = []
    position = 0
    while position < len(text):
        if text[position] == "\\" and position + 1 < len(text):
            output.append(html.escape(text[position + 1], quote=False))
            position += 2
            continue

        if text[position] == "`":
            run_end = position + 1
            while run_end < len(text) and text[run_end] == "`":
                run_end += 1
            marker = text[position:run_end]
            closing = _find_unescaped(text, marker, run_end)
            if closing >= 0:
                code = text[run_end:closing].replace("\n", " ")
                output.append(f"<code>{html.escape(code, quote=False)}</code>")
                position = closing + len(marker)
                continue

        image_match = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", text[position:])
        if image_match:
            alt, destination = image_match.groups()
            output.append(
                f'<img alt="{html.escape(alt, quote=True)}" '
                f'src="{html.escape(destination.strip(), quote=True)}" />'
            )
            position += image_match.end()
            continue

        link_match = re.match(r"\[([^\]]+)\]\(([^)]+)\)", text[position:])
        if link_match:
            label, destination = link_match.groups()
            href = destination.strip().split(None, 1)[0]
            output.append(
                f'<a href="{html.escape(href, quote=True)}">'
                f"{_inline_markdown(label)}</a>"
            )
            position += link_match.end()
            continue

        raw_html = _INLINE_HTML_RE.match(text, position)
        if raw_html:
            output.append(raw_html.group(0))
            position = raw_html.end()
            continue

        delimiter_match = None
        for marker, tag in (
            ("**", "strong"),
            ("__", "strong"),
            ("~~", "del"),
            ("*", "em"),
            ("_", "em"),
        ):
            if not text.startswith(marker, position):
                continue
            closing = _find_unescaped(text, marker, position + len(marker))
            if closing > position + len(marker):
                delimiter_match = (marker, tag, closing)
                break
        if delimiter_match:
            marker, tag, closing = delimiter_match
            content = text[position + len(marker) : closing]
            output.append(f"<{tag}>{_inline_markdown(content)}</{tag}>")
            position = closing + len(marker)
            continue

        output.append(html.escape(text[position], quote=False))
        position += 1
    return "".join(output)


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip().strip("|")
    return [cell.strip() for cell in stripped.split("|")]


def _markdown_to_html(text: str) -> str:
    """Parse the supported block Markdown subset without external packages."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    position = 0
    while position < len(lines):
        line = lines[position]
        if not line.strip():
            position += 1
            continue

        fence = _FENCE_RE.match(line)
        if fence:
            marker = fence.group(1)
            position += 1
            code_lines: list[str] = []
            while position < len(lines) and not re.match(
                rf"^\s{{0,3}}{re.escape(marker[0])}{{{len(marker)},}}\s*$",
                lines[position],
            ):
                code_lines.append(lines[position])
                position += 1
            if position < len(lines):
                position += 1
            code = html.escape("\n".join(code_lines), quote=False)
            blocks.append(f"<pre><code>{code}</code></pre>")
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            blocks.append(f"<h{level}>{_inline_markdown(heading.group(2))}</h{level}>")
            position += 1
            continue

        if re.match(r"^\s{0,3}(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$", line):
            blocks.append("<hr />")
            position += 1
            continue

        if re.match(r"^\s{0,3}> ?", line):
            quote_lines: list[str] = []
            while position < len(lines) and re.match(r"^\s{0,3}> ?", lines[position]):
                quote_lines.append(re.sub(r"^\s{0,3}> ?", "", lines[position]))
                position += 1
            blocks.append(f"<blockquote>{_markdown_to_html(chr(10).join(quote_lines))}</blockquote>")
            continue

        unordered = _UNORDERED_RE.match(line)
        ordered = _ORDERED_RE.match(line)
        list_match = unordered or ordered
        if list_match:
            ordered_list = ordered is not None
            tag = "ol" if ordered_list else "ul"
            start_attr = f' start="{ordered.group(1)}"' if ordered_list else ""
            items: list[str] = []
            while position < len(lines):
                match = _ORDERED_RE.match(lines[position]) if ordered_list else _UNORDERED_RE.match(lines[position])
                if not match:
                    break
                items.append(f"<li>{_inline_markdown(match.group(2))}</li>")
                position += 1
            blocks.append(f"<{tag}{start_attr}>{''.join(items)}</{tag}>")
            continue

        if (
            position + 1 < len(lines)
            and "|" in line
            and all(_TABLE_CELL_SEPARATOR_RE.match(cell) for cell in _split_table_row(lines[position + 1]))
        ):
            headers = _split_table_row(line)
            position += 2
            body_rows: list[list[str]] = []
            while position < len(lines) and lines[position].strip() and "|" in lines[position]:
                body_rows.append(_split_table_row(lines[position]))
                position += 1
            head = "<thead><tr>" + "".join(
                f"<th>{_inline_markdown(cell)}</th>" for cell in headers
            ) + "</tr></thead>"
            body = "<tbody>" + "".join(
                "<tr>" + "".join(f"<td>{_inline_markdown(cell)}</td>" for cell in row) + "</tr>"
                for row in body_rows
            ) + "</tbody>"
            blocks.append(f"<table>{head}{body}</table>")
            continue

        if _RAW_HTML_BLOCK_RE.match(line):
            raw_lines: list[str] = []
            while position < len(lines) and lines[position].strip():
                raw_lines.append(lines[position])
                position += 1
            blocks.append("\n".join(raw_lines))
            continue

        paragraph_lines: list[str] = []
        while position < len(lines) and lines[position].strip():
            if paragraph_lines and (
                _FENCE_RE.match(lines[position])
                or _HEADING_RE.match(lines[position])
                or _UNORDERED_RE.match(lines[position])
                or _ORDERED_RE.match(lines[position])
                or re.match(r"^\s{0,3}> ?", lines[position])
                or _RAW_HTML_BLOCK_RE.match(lines[position])
            ):
                break
            paragraph_lines.append(lines[position])
            position += 1
        if not paragraph_lines:
            # Defensive progress for a line that starts a recognized block but
            # was not consumed above.
            paragraph_lines.append(lines[position])
            position += 1
        blocks.append(f"<p>{_inline_markdown(' '.join(paragraph_lines))}</p>")

    return "\n".join(blocks)


# Backwards-compatible private names; text measurement is owned by io now.
_char_width = terminal.char_width
_text_width = terminal.display_width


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
        "li",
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

        if tag in self._BLOCK_TAGS and tag not in ("li", "tr", "thead", "tbody"):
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
    html_text = _markdown_to_html(text)
    parser = _TerminalMarkdownParser(width=max(1, width))
    parser.feed(html_text)
    parser.close()
    return parser.finish()


def markdown_to_echo_markup(text: str, width: int | None = None) -> str:
    """Return a complete Markdown document as safe bbsengine6 echo markup."""
    return "\n".join(line.markup for line in markdown_to_echo_lines(text, width=width))
