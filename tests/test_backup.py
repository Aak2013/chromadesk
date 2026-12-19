"""Pure backup logic: JSON shape and match keys, no shell calls."""
import unittest

from chromadesk import backup, move


def sample_snapshot() -> move.DesktopSnapshot:
    return move.DesktopSnapshot(
        items=[
            move.DesktopItem(
                name="foo.lnk", path=r"C:\Users\Me\Desktop\foo.lnk",
                position=(28, 2),
            ),
            move.DesktopItem(name="此电脑", path="", position=(178, 2)),
        ],
        spacing=(150, 204),
        flags=0x40200224,
    )


class EncodeDecodeTest(unittest.TestCase):
    def test_roundtrip_keeps_positions_and_keys(self):
        data = backup.encode(sample_snapshot())
        self.assertEqual(data["version"], backup.FORMAT_VERSION)
        self.assertEqual(data["spacing"], [150, 204])
        self.assertEqual(data["flags"], 0x40200224)

        wanted = backup.decode(data)
        self.assertEqual(wanted[move._key(r"C:\Users\Me\Desktop\foo.lnk")], (28, 2))
        self.assertEqual(wanted["display:此电脑"], (178, 2))

    def test_unknown_version_is_rejected(self):
        with self.assertRaises(ValueError):
            backup.decode({"version": 99, "items": []})


class PathTest(unittest.TestCase):
    def test_default_path_is_timestamped_under_localappdata(self):
        path = backup.default_path()
        self.assertEqual(path.parent, backup.backup_dir())
        self.assertTrue(path.name.startswith("layout-"))
        self.assertEqual(path.suffix, ".json")
