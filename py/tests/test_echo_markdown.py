from __future__ import annotations

import pytest

from bbsengine6.io.echo import echo, setvar
from bbsengine6.io.markdown import markdown_to_echo_lines, markdown_to_echo_markup
from bbsengine6.interaction import new_session, use_session


def test_markdown_parser_formats_inline_and_block_syntax():
    rendered = markdown_to_echo_markup(
        "# Heading\n\nA **bold** and *italic* word with `code`.\n\n- first\n- second",
        width=40,
    )

    assert "Heading" in rendered
    assert "{bold}" in rendered
    assert "{italic}" in rendered
    assert "{cyan}" in rendered
    assert "• first" in rendered
    assert "• second" in rendered
    assert "<h1>" not in rendered


def test_markdown_code_keeps_echo_commands_literal():
    rendered = markdown_to_echo_markup("```text\n{red}raw{/all}\n```", width=40)

    assert "{{red}}raw{{/all}}" in rendered


def test_markdown_links_tables_and_images_have_terminal_fallbacks():
    rendered = markdown_to_echo_markup(
        "[guide](https://example.test)\n\n"
        "| Name | Value |\n| --- | --- |\n| item | 3 |\n\n"
        "![diagram](diagram.png)",
        width=60,
    )

    assert "guide" in rendered
    assert "(https://example.test)" in rendered
    assert "Name" in rendered and "Value" in rendered
    assert " | " in rendered
    assert "[Image: diagram]" in rendered
    assert "</img>" not in rendered


def test_echo_markdown_is_opt_in_and_literal_source_is_exact(capsys):
    echo("**bold**", end="", flush=False)
    assert capsys.readouterr().out == "**bold**"

    echo("**bold**", markdown=True, end="", flush=False)
    rendered = capsys.readouterr().out
    assert "bold" in rendered
    assert "**" not in rendered
    assert "\x1b[1m" in rendered

    source = "{red}:smile:{var:theanswer}"
    echo(source, literal=True, end="", flush=False)
    assert capsys.readouterr().out == source


def test_markdown_lines_wrap_to_requested_cell_width():
    lines = markdown_to_echo_lines("A **bold** word wraps here.", width=10)

    assert len(lines) > 1
    assert all(line.cells <= 10 for line in lines)


def test_raw_and_markdown_modes_cannot_be_combined():
    with pytest.raises(ValueError, match="cannot be combined"):
        echo("**bold**", markdown=True, literal=True, end="", flush=False)


def test_style_only_interprets_attributes_but_not_cursor_commands(capsys):
    echo(
        "{red}RED{/red}{strike}gone{/strike} {curpos:5,27}",
        style_only=True,
        end="",
        wordwrap=False,
        flush=False,
    )
    rendered = capsys.readouterr().out
    assert "RED" in rendered
    assert "gone" in rendered
    assert "\x1b[5;27H" not in rendered
    assert "{curpos:5,27}" in rendered


def test_style_only_expands_variables_with_the_same_command_filter(capsys):
    with use_session(new_session()):
        setvar("preview.style", "{red}RED{/red}{curpos:5,27}")
        echo(
            "{var:preview.style}",
            style_only=True,
            end="",
            wordwrap=False,
            flush=False,
        )
        rendered = capsys.readouterr().out

    assert "RED" in rendered
    assert "{curpos:5,27}" in rendered
    assert "\x1b[5;27H" not in rendered
