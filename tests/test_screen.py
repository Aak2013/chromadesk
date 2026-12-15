"""Grid geometry: the OS is stubbed out, only the arithmetic is under test."""
import unittest
from unittest import mock

from chromadesk import screen


class GridSizeTest(unittest.TestCase):
    def grid(self, pitch, area):
        with mock.patch.object(screen, "icon_spacing", return_value=pitch), \
                mock.patch.object(screen, "work_area", return_value=area):
            with self.assertLogs("chromadesk", level="INFO"):
                return screen.grid_size()

    def test_this_machines_shape(self):
        self.assertEqual(self.grid((150, 150), (2880, 1704)), (19, 11))

    def test_partial_cells_are_dropped(self):
        self.assertEqual(self.grid((100, 100), (250, 250)), (2, 2))

    def test_falls_back_when_the_pitch_is_missing(self):
        with self.assertLogs("chromadesk", level="WARNING"):
            with mock.patch.object(screen, "icon_spacing", return_value=(0, 0)), \
                    mock.patch.object(screen, "work_area", return_value=(1920, 1080)):
                self.assertEqual(screen.grid_size(), screen._FALLBACK)

    def test_falls_back_when_the_work_area_is_missing(self):
        with self.assertLogs("chromadesk", level="WARNING"):
            with mock.patch.object(screen, "icon_spacing", return_value=(100, 100)), \
                    mock.patch.object(screen, "work_area", return_value=(0, 0)):
                self.assertEqual(screen.grid_size(), screen._FALLBACK)


if __name__ == "__main__":
    unittest.main()
