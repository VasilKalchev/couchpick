import unittest
import xml.etree.ElementTree as ET

from PySide6.QtGui import QImageReader

from couchpick import demo


class DemoGames(unittest.TestCase):
    def test_keys_unique_and_art_valid(self):
        games = demo.games()
        self.assertEqual(len({g.key for g in games}), len(games))
        for g in games:
            for kind, (w, h) in demo.SIZES.items():
                path = getattr(g, f"art_{kind}")
                if path is None:
                    continue
                ET.parse(path)  # well-formed (titles with "&" in them)
                size = QImageReader(path).size()
                self.assertEqual((size.width(), size.height()), (w, h), path)

    def test_some_without_art(self):
        self.assertTrue(any(g.art_tall is None for g in demo.games()))
