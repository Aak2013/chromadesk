"""Pure layout logic: no shell calls, no pixels."""
import unittest

from chromadesk.arrange import (
    band_widths, block_size, build, build_bands, pack, ring_cut, split,
    split_columns,
)

Oklch = tuple[float, float, float]


def gray(lightness: float) -> Oklch:
    return (lightness, 0.0, -1.0)


def hue_color(lightness: float, chroma: float, hue: float) -> Oklch:
    return (lightness, chroma, hue)


class RingCutTest(unittest.TestCase):
    def test_empty_list(self):
        self.assertEqual(ring_cut([]), 0.0)

    def test_single_hue_is_cut_opposite(self):
        self.assertAlmostEqual(ring_cut([100.0]), 280.0)

    def test_widest_gap_wins(self):
        self.assertAlmostEqual(ring_cut([10.0, 10.0, 10.0, 200.0]), 105.0)

    def test_gap_across_zero(self):
        self.assertAlmostEqual(ring_cut([350.0, 10.0]), 180.0)

    def test_even_split_takes_the_first_gap(self):
        self.assertAlmostEqual(ring_cut([0.0, 180.0]), 90.0)

    def test_sparse_hues_are_not_pinned_to_zero(self):
        # the old "emptiest bucket" version returned 0.0 here, which rotated nothing
        self.assertNotEqual(ring_cut([20.0, 40.0, 60.0, 200.0]), 0.0)


class SplitTest(unittest.TestCase):
    def test_grays_are_separated(self):
        colors = {"g": gray(0.5), "a": hue_color(0.5, 0.2, 10.0)}
        grays, huey = split(colors)
        self.assertEqual(grays, ["g"])
        self.assertEqual([path for path, _ in huey], ["a"])

    def test_ring_order_starts_after_the_gap(self):
        colors = {
            "red": hue_color(0.5, 0.2, 10.0),
            "cyan": hue_color(0.5, 0.2, 180.0),
            "magenta": hue_color(0.5, 0.2, 350.0),
        }
        _, huey = split(colors)
        self.assertEqual([path for path, _ in huey], ["cyan", "magenta", "red"])

    def test_empty(self):
        self.assertEqual(split({}), ([], []))


class SplitColumnsTest(unittest.TestCase):
    def test_width_is_proportional_to_counts(self):
        # 15 gray vs 27 hued over 8 columns: 8*15/42 = 2.86 -> 3 + 5
        self.assertEqual(split_columns(15, 27, 8), (3, 5))

    def test_exact_ratio_needs_no_rounding(self):
        # 15 vs 27 over 14 columns: 14*15/42 = 5 exactly -> 5 + 9, both 3 rows tall
        self.assertEqual(split_columns(15, 27, 14), (5, 9))

    def test_only_grays(self):
        self.assertEqual(split_columns(5, 0, 7), (7, 0))

    def test_only_hues(self):
        self.assertEqual(split_columns(0, 24, 12), (0, 12))

    def test_rounded_split(self):
        self.assertEqual(split_columns(3, 5, 4), (2, 2))

    def test_even_counts(self):
        self.assertEqual(split_columns(1, 1, 8), (4, 4))


class BlockSizeTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(block_size(0, 0, 19), (0, 0))

    def test_this_machines_case(self):
        # 42 icons, 15 of them gray: 3 rows of 19, shrunk to 14 = 5 gray + 9 hued,
        # which lands on 3 rows on both sides with no empty cell
        self.assertEqual(block_size(42, 15, 19), (14, 3))

    def test_shrinks_to_a_filled_rectangle(self):
        self.assertEqual(block_size(24, 0, 19), (12, 2))

    def test_fits_in_one_row(self):
        self.assertEqual(block_size(5, 2, 19), (5, 1))

    def test_gray_band_is_never_a_thin_strip(self):
        # 16 grays of 20 icons get 8 of the 10 columns, not 2
        width, rows = block_size(20, 16, 19)
        self.assertEqual((width, rows), (10, 2))
        gray_cols, hued_cols = split_columns(16, 4, width)
        self.assertEqual((gray_cols, hued_cols), (8, 2))


class BandWidthsTest(unittest.TestCase):
    def test_uses_the_seven_rows_left_by_parking(self):
        # 43 icons (16 gray) on a 19x7 area: 3 gray rows x 6 cols + 4 hued rows x 7 cols
        self.assertEqual(band_widths(43, 16, 19, 7), (6, 7))

    def test_six_row_desktop_picks_a_wider_split(self):
        gray_cols, color_cols = band_widths(43, 16, 19, 6)
        rows = -(-16 // gray_cols) + -(-27 // color_cols)
        self.assertEqual(rows, 6)
        self.assertLessEqual(max(gray_cols, color_cols), 8)

    def test_no_height_fits_falls_back_to_proportional_split(self):
        width, _ = block_size(43, 16, 19)
        self.assertEqual(band_widths(43, 16, 19, 2),
                         split_columns(16, 27, width))

    def test_narrow_column_limit_is_respected(self):
        gray_cols, color_cols = band_widths(43, 16, 5, 7)
        self.assertLessEqual(gray_cols, 5)
        self.assertLessEqual(color_cols, 5)

    def test_only_grays(self):
        self.assertEqual(band_widths(16, 16, 19, 7), (3, 0))


class PackTest(unittest.TestCase):
    def test_rows_are_cut_and_sorted_dark_to_light(self):
        colors = {"a": gray(0.2), "b": gray(0.8), "c": gray(0.5)}
        self.assertEqual(pack(["b", "a", "c"], 2, colors), [["a", "b"], ["c"]])

    def test_exact_fit(self):
        colors = {"a": gray(0.1), "b": gray(0.2)}
        self.assertEqual(pack(["a", "b"], 2, colors), [["a", "b"]])

    def test_empty(self):
        self.assertEqual(pack([], 3, {}), [])


class BuildTest(unittest.TestCase):
    def colors(self):
        return {
            "g1": gray(0.9), "g2": gray(0.1), "g3": gray(0.5),
            "c1": hue_color(0.3, 0.2, 20.0), "c2": hue_color(0.4, 0.2, 30.0),
            "c3": hue_color(0.5, 0.2, 40.0), "c4": hue_color(0.6, 0.2, 50.0),
            "c5": hue_color(0.7, 0.2, 60.0),
        }

    def test_grays_get_their_own_leading_columns(self):
        # 3 grays + 5 hued over 4 columns -> 2 gray cols + 2 hued cols, 3 rows
        rect = build(self.colors(), 4)
        self.assertEqual([len(row) for row in rect], [4, 4, 4])
        self.assertEqual(rect[0][:2], ["g2", "g1"])
        self.assertEqual(rect[1][:2], ["g3", ""])
        self.assertEqual(sorted(p for row in rect for p in row[:2] if p),
                         ["g1", "g2", "g3"])

    def test_each_band_is_sorted_by_lightness(self):
        colors = self.colors()
        for row in build(colors, 4):
            gray = [p for p in row[:2] if p]
            hued = [p for p in row[2:] if p]
            self.assertEqual(gray, sorted(gray, key=lambda path: colors[path][0]))
            self.assertEqual(hued, sorted(hued, key=lambda path: colors[path][0]))

    def test_every_icon_placed_exactly_once(self):
        colors = self.colors()
        flat = [path for row in build(colors, 4) for path in row if path]
        self.assertEqual(sorted(flat), sorted(colors))

    def test_rows_never_exceed_the_requested_width(self):
        for row in build(self.colors(), 4):
            self.assertLessEqual(len(row), 4)

    def test_bands_form_one_rectangle(self):
        # 15 gray + 27 hued in 14 columns = 5 + 9, three rows each, no empty cell
        colors = {f"g{i}": gray(0.1 * i) for i in range(1, 16)}
        colors.update({f"c{i}": hue_color(0.5, 0.2, 10.0 * i) for i in range(1, 28)})
        rect = build(colors, 14)
        self.assertEqual([len(row) for row in rect], [14, 14, 14])
        self.assertFalse(any(p == "" for row in rect for p in row))

    def test_short_band_is_padded_not_shifted(self):
        rect = build(self.colors(), 4)
        # row 1 has only one gray: the hued band still starts at column 2
        self.assertEqual(rect[1][2:], ["c3", "c4"])

    def test_empty_input(self):
        self.assertEqual(build({}, 5), [])

    def test_rejects_zero_width(self):
        with self.assertRaises(ValueError):
            build(self.colors(), 0)


if __name__ == "__main__":
    unittest.main()
