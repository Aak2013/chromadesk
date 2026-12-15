"""Colour pipeline on synthetic images: no shell, no desktop."""
import unittest
from unittest import mock

from PIL import Image

import chromadesk.color as color


def solid(rgba, size=(16, 16)):
    return Image.new("RGBA", size, rgba)


def with_block(block, block_box=(0, 0, 4, 4), size=(16, 16)):
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    img.paste(Image.new("RGBA", (block_box[2], block_box[3]), block), block_box)
    return img


class CountsTest(unittest.TestCase):
    def test_fully_transparent_never_counts(self):
        self.assertFalse(color._counts(0, use_alpha=True))
        self.assertFalse(color._counts(0, use_alpha=False))

    def test_opaque_pass_drops_semi_transparent(self):
        self.assertTrue(color._counts(255, use_alpha=True))
        self.assertFalse(color._counts(100, use_alpha=True))

    def test_fallback_keeps_semi_transparent(self):
        self.assertTrue(color._counts(100, use_alpha=False))


class SampleIconTest(unittest.TestCase):
    def test_solid_red(self):
        sample = color.sample_icon(solid((255, 0, 0, 255)))
        self.assertIsNotNone(sample)
        red, green, blue = sample.rgb
        self.assertAlmostEqual(red, 1.0, places=2)
        self.assertEqual((green, blue), (0.0, 0.0))
        self.assertAlmostEqual(sample.opaque, 1.0)
        self.assertAlmostEqual(sample.share, 1.0)
        self.assertEqual(sample.pixels, 16 * 16)

    def test_transparent_pixels_are_ignored(self):
        sample = color.sample_icon(with_block((255, 0, 0, 255)))
        self.assertIsNotNone(sample)
        self.assertAlmostEqual(sample.rgb[0], 1.0, places=2)
        self.assertLess(sample.opaque, 0.1)

    def test_faint_icon_is_not_turned_black(self):
        # 2% opaque is what a dark glyph on a transparent canvas looks like
        sample = color.sample_icon(with_block((255, 0, 0, 100)))
        self.assertIsNotNone(sample)
        self.assertGreater(sample.rgb[0], 0.5)

    def test_fully_transparent_image_has_no_colour(self):
        with self.assertLogs("chromadesk", level="WARNING") as logs:
            self.assertIsNone(color.sample_icon(solid((0, 0, 0, 0))))
        self.assertIn("No visible pixels", "\n".join(logs.output))

    def test_source_image_is_not_resized(self):
        img = solid((10, 200, 30, 255), (64, 64))
        color.sample_icon(img)
        self.assertEqual(img.size, (64, 64))


class RepresentativeColorTest(unittest.TestCase):
    def test_red_is_chromatic(self):
        found = color.representative_color(solid((255, 0, 0, 255)))
        self.assertIsNotNone(found)
        (lightness, chroma, hue), sample = found
        self.assertGreater(chroma, color.ACHROMATIC)
        self.assertAlmostEqual(hue, 29.2, places=0)
        self.assertIsInstance(sample, color.Sample)

    def test_grey_has_no_hue(self):
        found = color.representative_color(solid((128, 128, 128, 255)))
        self.assertIsNotNone(found)
        (lightness, chroma, hue), _ = found
        self.assertEqual(hue, -1.0)
        self.assertLess(chroma, color.ACHROMATIC)
        self.assertAlmostEqual(lightness, 0.6, places=1)

    def test_transparent_image(self):
        self.assertIsNone(color.representative_color(solid((0, 0, 0, 0))))


class ColorsForTest(unittest.TestCase):
    def test_one_entry_per_icon(self):
        icons = {r"C:\x\a.lnk": solid((255, 0, 0, 255))}
        with self.assertLogs("chromadesk", level="INFO"):
            result = color.colors_for(icons)
        self.assertEqual(list(result), [r"C:\x\a.lnk"])

    def test_missing_image_is_skipped_with_a_warning(self):
        with self.assertLogs("chromadesk", level="WARNING") as logs:
            self.assertEqual(color.colors_for({"b.lnk": None}), {})
        self.assertIn("No icon extracted", "\n".join(logs.output))

    def test_overrides_win(self):
        override = {"c.lnk": (0.5, 0.0, -1.0)}
        icons = {r"C:\x\c.lnk": solid((255, 0, 0, 255))}
        with mock.patch.object(color, "load_overrides", return_value=override):
            with self.assertLogs("chromadesk", level="INFO") as logs:
                result = color.colors_for(icons)
        self.assertEqual(result[r"C:\x\c.lnk"], (0.5, 0.0, -1.0))
        self.assertIn("[override]", "\n".join(logs.output))


class LogColorTest(unittest.TestCase):
    def test_unknown_source_and_no_sample(self):
        with self.assertLogs("chromadesk", level="INFO") as logs:
            color.log_color(r"C:\x\a.lnk", (0.5, 0.2, 30.0), None, None)
        line = "\n".join(logs.output)
        self.assertIn("unknown source", line)
        self.assertIn("no sample", line)
        self.assertIn("H=30.0", line)

    def test_near_cutoff_is_flagged(self):
        sample = color.Sample(rgb=(0.9, 0.9, 0.9), share=0.5, opaque=1.0, pixels=16)
        with self.assertLogs("chromadesk", level="INFO") as logs:
            color.log_color("a.lnk", (0.9, 0.045, 250.0), sample, None)
        self.assertIn("near achromatic cutoff", "\n".join(logs.output))

    def test_gray_hue_prints_as_gray(self):
        with self.assertLogs("chromadesk", level="INFO") as logs:
            color.log_color("a.lnk", (0.5, 0.0, -1.0), None, None)
        self.assertIn("H=gray", "\n".join(logs.output))

    def test_origin_is_printed(self):
        sample = color.Sample(rgb=(1.0, 0.0, 0.0), share=1.0, opaque=1.0, pixels=256)
        with self.assertLogs("chromadesk", level="INFO") as logs:
            color.log_color("a.lnk", (0.6, 0.25, 29.0), sample,
                            {"a.lnk": "shell-item-image 256x256"})
        self.assertIn("shell-item-image 256x256", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
