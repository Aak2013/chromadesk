"""Pure layout logic: no shell calls, no pixels."""
import unittest

from chromadesk.arrange import block_size, build, pack, ring_cut, split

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


class BlockSizeTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(block_size(0, 0, 19), (0, 0))

    def test_this_machines_case(self):
        # 42 icons, 15 of them gray, 19 grid columns -> 3 rows of 15
        self.assertEqual(block_size(42, 15, 19), (15, 3))

    def test_gray_band_is_never_split(self):
        self.assertEqual(block_size(20, 16, 19), (16, 2))

    def test_shrinks_narrower_than_the_grid(self):
        self.assertEqual(block_size(24, 0, 19), (12, 2))

    def test_fits_in_one_row(self):
        self.assertEqual(block_size(5, 2, 19), (5, 1))

    def test_never_wider_than_the_grid(self):
        self.assertEqual(block_size(3, 40, 19), (19, 1))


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

    def test_grays_get_their_own_leading_rows(self):
        rect = build(self.colors(), 4)
        self.assertEqual([len(row) for row in rect], [3, 4, 1])
        self.assertEqual(sorted(rect[0]), ["g1", "g2", "g3"])

    def test_every_row_is_sorted_by_lightness(self):
        colors = self.colors()
        for row in build(colors, 4):
            self.assertEqual(row, sorted(row, key=lambda path: colors[path][0]))

    def test_every_icon_placed_exactly_once(self):
        colors = self.colors()
        flat = [path for row in build(colors, 4) for path in row]
        self.assertEqual(sorted(flat), sorted(colors))

    def test_rows_never_exceed_the_requested_width(self):
        for row in build(self.colors(), 4):
            self.assertLessEqual(len(row), 4)

    def test_empty_input(self):
        self.assertEqual(build({}, 5), [])

    def test_rejects_zero_width(self):
        with self.assertRaises(ValueError):
            build(self.colors(), 0)


if __name__ == "__main__":
    unittest.main()
