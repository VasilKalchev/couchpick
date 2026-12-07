import unittest

from PySide6.QtGui import QImageReader

from couchpick import demo


class DemoGames(unittest.TestCase):
    def test_keys_unique_and_posters_sized(self):
        games = demo.games()
        self.assertEqual(len({g.key for g in games}), len(games))
        for g in games:
            for kind, (w, h) in demo.SIZES.items():
                path = getattr(g, f"art_{kind}")
                if path is None:
                    continue
                size = QImageReader(path).size()
                self.assertEqual((size.width(), size.height()), (w, h), path)

    def test_every_game_has_a_poster(self):  # they make the screenshots: no empty tiles
        self.assertTrue(all(g.art_tall and g.art_wide for g in demo.games()))
