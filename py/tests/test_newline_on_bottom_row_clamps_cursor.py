"""A newline on the bottom row of the scroll region leaves the tracked cursor there, not past it.

With a scroll region set (bottombar.init), the bottom of text is the region's last row, not the screen's. The bar
sits below it. echo() used to add one to the tracked row on every "\n" with no upper bound, so output from the bottom
of the region pushed the tracked row onto the bar, and the next prompt was drawn over it.
"""

import importlib
import unittest
from unittest.mock import patch

common = importlib.import_module("bbsengine6.io.common")
E = importlib.import_module("bbsengine6.io.echo")


class TestNewlineOnBottomRow(unittest.TestCase):
    def _echo_lines(self, screen: int, start_row: int, n: int, scroll_bottom=None) -> int:
        st = common._get_terminal_state()
        st.cursor_row, st.cursor_col, st.scroll_bottom = start_row, 1, scroll_bottom
        with patch.object(E.terminal, "lines", return_value=screen), \
             patch.object(E.terminal, "columns", return_value=80), \
             patch.object(E, "write_current_output_stream"):
            for _ in range(n):
                E.echo("help line", wordwrap=False)
        return st.cursor_row

    def test_newlines_stay_inside_the_scroll_region(self):
        # Screen 25 rows, bottombar on row 25, region ends at 24.
        row = self._echo_lines(25, start_row=22, n=10, scroll_bottom=24)
        self.assertEqual(row, 24, "output from the region must not move the tracked row onto the bottombar")

    def test_newlines_above_the_region_bottom_still_advance(self):
        row = self._echo_lines(25, start_row=5, n=3, scroll_bottom=24)
        self.assertEqual(row, 8)

    def test_without_a_region_the_screen_height_is_the_bottom(self):
        row = self._echo_lines(24, start_row=24, n=10, scroll_bottom=None)
        self.assertEqual(row, 24)


if __name__ == "__main__":
    unittest.main()
