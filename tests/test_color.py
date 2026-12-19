"""Colour sampling: representative hue, especially for low-opacity artwork."""
import unittest

from PIL import Image, ImageDraw

from chromadesk.color import ACHROMATIC, representative_color


class ShadowTest(unittest.TestCase):
    def test_soft_shadow_does_not_hide_small_colorful_artwork(self):
        # 1.5% opaque yellow core on a large 30/255-alpha black drop shadow,
        # the shape ShellItemImageFactory returns for some icons.
        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 63, 63), fill=(20, 20, 20, 30))
        draw.rectangle((27, 27, 36, 36), fill=(255, 193, 7, 255))

        found = representative_color(image)
        self.assertIsNotNone(found)
        (_, chroma, hue), _ = found
        self.assertGreater(chroma, ACHROMATIC)
        self.assertGreaterEqual(hue, 0.0)

    def test_fully_transparent_image_has_no_color(self):
        image = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        self.assertIsNone(representative_color(image))


if __name__ == "__main__":
    unittest.main()
