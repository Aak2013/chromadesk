"""Pure move logic: grid maths only, no shell calls."""
import unittest

from chromadesk.move import (
    DesktopItem, _fitting_layout, cells, columns_for, fits_on_desktop,
    grid_origin, grid_point, parking_cells, parking_rows_for, rows_for,
)


class CellsTest(unittest.TestCase):
    def test_row_and_column_by_layout_position(self):
        rect = [["a", "b"], ["c"]]
        self.assertEqual(cells(rect), {"a": (0, 0), "b": (0, 1), "c": (1, 0)})

    def test_paths_match_regardless_of_case_and_separators(self):
        rect = [[r"C:\Users\Me\Desktop\Foo.lnk"]]
        self.assertIn(r"c:\users\me\desktop\foo.lnk", cells(rect))

    def test_padding_cells_keep_columns_but_are_not_icons(self):
        rect = [["a", "", "b"], ["", "c", ""]]
        self.assertEqual(cells(rect), {"a": (0, 0), "b": (0, 2), "c": (1, 1)})


class GridOriginTest(unittest.TestCase):
    def test_empty_desktop_falls_back_to_zero(self):
        self.assertEqual(grid_origin([], (150, 204)), (0, 0))

    def test_origin_is_the_grid_inset(self):
        positions = [(28, 3), (178, 3), (28, 207), (178, 207)]
        self.assertEqual(grid_origin(positions, (150, 204)), (28, 3))

    def test_a_few_hand_dragged_icons_do_not_move_the_grid(self):
        positions = [(28, 3)] * 10 + [(61, 77), (199, 13)]
        self.assertEqual(grid_origin(positions, (150, 204)), (28, 3))

    def test_zero_spacing_is_not_divided_by(self):
        self.assertEqual(grid_origin([(1, 2)], (0, 0)), (0, 0))


class GridPointTest(unittest.TestCase):
    def test_columns_go_right_rows_go_down(self):
        self.assertEqual(grid_point(2, 3, (150, 204), (28, 3)), (478, 411))

    def test_default_origin_is_zero(self):
        self.assertEqual(grid_point(1, 1, (75, 75)), (75, 75))


class ParkingCellsTest(unittest.TestCase):
    def test_starts_on_the_row_below_the_block(self):
        self.assertEqual(parking_cells(2, 3, 2, 5, 8), [(3, 0), (3, 1)])

    def test_wraps_at_the_column_count_while_on_screen(self):
        self.assertEqual(
            parking_cells(2, 2, 5, 3, 8),
            [(2, 0), (2, 1), (2, 2), (3, 0), (3, 1)],
        )

    def test_full_height_block_parks_beside_the_block_not_below(self):
        # 8-row desktop already filled top to bottom: use columns to the right
        self.assertEqual(
            parking_cells(2, 3, 3, 5, 3),
            [(0, 2), (1, 2), (2, 2)],
        )

    def test_below_rows_come_before_columns_to_the_right(self):
        self.assertEqual(
            parking_cells(2, 2, 5, 4, 3),
            [(2, 0), (2, 1), (2, 2), (2, 3), (0, 2)],
        )

    def test_too_many_items_spill_below_the_visible_rows_last(self):
        self.assertEqual(
            parking_cells(2, 3, 5, 3, 3),
            [(0, 2), (1, 2), (2, 2), (3, 0), (3, 1)],
        )

    def test_no_leftovers_needs_no_cells(self):
        self.assertEqual(parking_cells(2, 2, 0, 3, 3), [])

    def test_column_count_is_never_zero(self):
        self.assertEqual(parking_cells(1, 1, 2, 0, 1), [(1, 0), (2, 0)])


class ParkingRowsTest(unittest.TestCase):
    def test_no_leftovers_need_no_rows(self):
        self.assertEqual(parking_rows_for(0, 19), 0)

    def test_partial_row_counts_as_one(self):
        self.assertEqual(parking_rows_for(12, 19), 1)
        self.assertEqual(parking_rows_for(19, 19), 1)
        self.assertEqual(parking_rows_for(20, 19), 2)

    def test_zero_columns_still_uses_one_column(self):
        self.assertEqual(parking_rows_for(3, 0), 3)

    def test_eight_row_desktop_leaves_a_row_for_parking(self):
        # 43 .lnk in 8 rows would push 12 leftovers to row 9
        self.assertFalse(fits_on_desktop(8, 12, 19, 8))
        # 6-row block + 1 parking row = 7 rows, fits (with a spare row)
        self.assertTrue(fits_on_desktop(6, 12, 19, 8))
        # 7-row block + 1 parking row = exactly 8
        self.assertTrue(fits_on_desktop(7, 12, 19, 8))
        # 7-row block with 20 leftovers needs a second parking row -> no
        self.assertFalse(fits_on_desktop(7, 20, 19, 8))


class FittingLayoutTest(unittest.TestCase):
    def setUp(self):
        self.paths = [f"C:\\Desktop\\{i}.lnk" for i in range(12)]
        self.items = [
            DesktopItem(name=f"{i}.lnk", path=path, position=(i * 10, 0))
            for i, path in enumerate(self.paths)
        ] + [
            DesktopItem(name=f"other{i}", path=f"C:\\Desktop\\other{i}",
                        position=(0, 0))
            for i in range(3)
        ]

    def arrange(self, calls):
        def fake(width, rows=None):
            calls.append((width, rows))
            fitting = []
            for w in range(1, width + 1):
                height = -(-len(self.paths) // w)
                if rows is None or height <= rows:
                    fitting.append((w, height))
            if rows is None:
                height = min(h for _, h in fitting)
                w = min(w for w, h in fitting if h == height)
            elif not fitting:
                w = width
                height = -(-len(self.paths) // w)
            else:
                # tallest block, then narrowest (matches fitted_block_size)
                height = max(h for _, h in fitting)
                w = min(w for w, h in fitting if h == height)
            rows_out = [self.paths[i:i + w] for i in range(0, len(self.paths), w)]
            return rows_out[:height]
        return fake

    def test_uses_all_available_rows_after_parking(self):
        calls = []
        # 4-row desktop, 5 columns, 3 leftovers -> 1 parking row -> 3 rows block
        rect = _fitting_layout(self.arrange(calls), 5, 5, 4, self.items)
        self.assertEqual(len(rect), 3)
        self.assertEqual(calls, [(5, None), (5, 3)])

    def test_widens_when_requested_columns_cannot_reach_the_rows(self):
        calls = []
        rect = _fitting_layout(self.arrange(calls), 3, 4, 4, self.items)
        self.assertEqual(len(rect), 3)
        self.assertEqual(calls[-1], (4, 3))

    def test_falls_back_to_probe_when_no_layout_fits(self):
        calls = []
        rect = _fitting_layout(self.arrange(calls), 1, 1, 1, self.items)
        self.assertEqual(len(rect), 12)
        self.assertEqual(calls, [(1, None)])


class ColumnsForTest(unittest.TestCase):
    def test_cells_that_fit_from_the_origin(self):
        # 2880 px wide, grid inset 27, pitch 150: x = 27, ..., 2727 = 19 cells
        self.assertEqual(columns_for(2880, (27, 2), (150, 204)), 19)

    def test_unknown_width_or_spacing_falls_back_to_one(self):
        self.assertEqual(columns_for(0, (0, 0), (75, 75)), 1)
        self.assertEqual(columns_for(800, (0, 0), (0, 0)), 1)

    def test_rows_that_fit_from_the_origin(self):
        # 1800 px tall, grid inset 2, pitch 204: y = 2, ..., 1430 = 8 rows
        self.assertEqual(rows_for(1800, (27, 2), (150, 204)), 8)

    def test_unknown_height_falls_back_to_one(self):
        self.assertEqual(rows_for(0, (0, 0), (75, 75)), 1)
