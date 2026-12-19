from __future__ import annotations

import pytest

from bbsengine6.io.terminal import char_width, display_width, expand_tabs, slice_cells


def test_char_width_covers_tabs_combining_and_wide_characters() -> None:
    assert char_width("a", 0) == 1
    assert char_width("\t", 0) == 8
    assert char_width("\t", 3) == 5
    assert char_width("\u0301", 1) == 0
    assert char_width("界", 0) == 2
    assert char_width("Ａ", 0) == 2


def test_char_width_rejects_invalid_character_and_tab_size() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        char_width("ab", 0)
    with pytest.raises(ValueError, match="tab_size"):
        char_width("\t", 0, tab_size=0)


def test_display_width_uses_tab_stops_from_start_column() -> None:
    assert display_width("a\t") == 8
    assert display_width("\t", start_column=3) == 5
    assert display_width("e\u0301界") == 3


def test_expand_tabs_respects_start_column_and_custom_tab_size() -> None:
    assert expand_tabs("x\t界") == "x       界"
    assert expand_tabs("\tX", start_column=3) == "     X"
    assert expand_tabs("a\tb", tab_size=4) == "a   b"


def test_slice_cells_clips_and_pads_to_requested_width() -> None:
    assert slice_cells("abcdef", 2, 3) == "cde"
    assert slice_cells("abc", 1, 4) == "bc  "
    assert slice_cells("abc", 1, 0) == ""
    assert slice_cells("abc", 1, -2) == ""


def test_slice_cells_does_not_split_wide_glyphs_at_either_edge() -> None:
    assert slice_cells("A界B", 0, 4) == "A界B"
    assert slice_cells("A界B", 2, 3) == " B "
    assert slice_cells("界", 0, 1) == " "
    assert slice_cells("界", 1, 1) == " "


def test_slice_cells_keeps_combining_marks_with_visible_base_text() -> None:
    assert slice_cells("e\u0301x", 0, 2) == "e\u0301x"
    assert slice_cells("e\u0301x", 1, 1) == "x"


def test_slice_cells_expands_tab_cells_across_viewport_edges() -> None:
    assert slice_cells("a\tb", 2, 4) == "    "
    assert slice_cells("12345678\tX", 7, 3) == "8  "
    assert slice_cells("a\tb", 6, 4) == "  b "


def test_slice_cells_custom_tab_size() -> None:
    assert slice_cells("a\tb", 2, 4, tab_size=4) == "  b "
