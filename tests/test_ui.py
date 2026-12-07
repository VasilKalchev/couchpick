import time
import unittest

from PySide6.QtCore import QRect
from PySide6.QtGui import QPaintEvent, QRegion
from PySide6.QtWidgets import QApplication

from couchpick import demo
from couchpick.config import load_config
from couchpick.games import load_recent, sort_games
from couchpick.paint import font, wrap_lines
from couchpick.ui import Menu, grid_step

app = QApplication.instance() or QApplication([])
LONG = "Chronicles of the Unreasonably Long Subtitle: The Complete Collector's Anniversary Edition"


def make_menu(view="posters"):
    cfg = load_config()
    cfg["view"] = view
    games = demo.games()
    sort_games(games, cfg, load_recent())
    m = Menu(app, games, None, cfg)
    m.resize(1280, 720)
    m.relayout()
    return m


class Grid(unittest.TestCase):
    def test_steps(self):
        self.assertEqual(grid_step(0, "left", 10, 4), 0)
        self.assertEqual(grid_step(3, "right", 10, 4), 4)
        self.assertEqual(grid_step(5, "up", 10, 4), 1)
        self.assertEqual(grid_step(1, "up", 10, 4), 1)
        self.assertEqual(grid_step(5, "down", 10, 4), 9)
        self.assertEqual(grid_step(7, "down", 10, 4), 9)  # to the last tile of a short final row
        self.assertEqual(grid_step(9, "down", 10, 4), 9)


class Wrap(unittest.TestCase):
    def test_elides_or_keeps_the_rest(self):
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(font(20))
        elided = wrap_lines(fm, LONG, 200)
        whole = wrap_lines(fm, LONG, 200, elide=False)
        self.assertEqual(len(elided), 2)
        self.assertTrue(elided[1].endswith("…"))
        self.assertEqual(" ".join(whole), LONG)


class Rendering(unittest.TestCase):
    def test_every_page_paints(self):
        for view in ("posters", "thumbnails"):
            m = make_menu(view)
            self.assertFalse(m.grab().isNull())
            for page in ("main", "games"):
                m.settings_open, m.settings_page = True, page
                self.assertFalse(m.grab().isNull())
            m.deleteLater()

    def test_moving(self):
        m = make_menu()
        m.move("right")
        self.assertEqual(m.sel, 1)
        m.move("down")
        self.assertEqual(m.sel, 1 + m.lay.cols)
        m.deleteLater()


class Marquee(unittest.TestCase):
    def full_paint(self, m):
        m.paintEvent(QPaintEvent(QRegion(m.rect())))

    def test_runs_only_for_a_long_title(self):
        m = make_menu()
        m.sel = [g.title for g in m.games].index(LONG)
        self.full_paint(m)
        self.assertTrue(m.marquee_timer.isActive())
        t0 = dict(m.marquees_drawn)
        time.sleep(0.05)
        m.paintEvent(QPaintEvent(QRegion(QRect(0, 0, 10, 10))))  # a partial repaint keeps the start times
        self.assertEqual(m.marquees_drawn, t0)
        m.sel = [g.title for g in m.games].index("Kitefall")
        self.full_paint(m)
        m._marquee_step()
        self.assertFalse(m.marquee_timer.isActive())
        m.deleteLater()


if __name__ == "__main__":
    unittest.main()
