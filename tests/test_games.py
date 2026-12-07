import tempfile
import unittest
from pathlib import Path

from couchpick import demo
from couchpick.config import DEFAULTS, load_config
from couchpick.games import is_gamepad, short_title, sort_games


def titles(games):
    return [g.title for g in games]


class Sorting(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config()
        self.games = demo.games()
        from couchpick.games import load_recent
        self.recent = load_recent()

    def test_recent_first_then_by_name(self):
        self.cfg["sort"] = "recent"
        sort_games(self.games, self.cfg, self.recent)
        self.assertEqual(titles(self.games)[:3], ["Switchback Postal", "Neon Drift Syndicate", "Saltmarsh Cartographer"])
        never = titles(self.games)[8:]  # not played: by name
        self.assertEqual(never, sorted(never, key=str.lower))

    def test_name(self):
        self.cfg["sort"] = "name"
        sort_games(self.games, self.cfg, self.recent)
        self.assertEqual(titles(self.games), sorted(titles(self.games), key=str.lower))

    def test_custom_keeps_listed_order_and_puts_new_games_last(self):
        self.cfg["sort"] = "custom"
        self.cfg["order"] = [demo.key("Quayside Signal"), demo.key("Kitefall")]
        sort_games(self.games, self.cfg, self.recent)
        self.assertEqual(titles(self.games)[:3], ["Quayside Signal", "Kitefall", "Switchback Postal"])


class ShortTitles(unittest.TestCase):
    def test_built_in_abbreviations(self):
        abbr = DEFAULTS["abbreviations"]
        self.assertEqual(short_title("Pocket Siege Tactics: The Definitive Edition", abbr), "Pocket Siege Tactics: DE")
        self.assertEqual(short_title("Grand Theft Auto 5", abbr), "GTA5")
        self.assertEqual(short_title("Kitefall", abbr), "Kitefall")

    def test_empty_switches_one_off(self):
        abbr = {**DEFAULTS["abbreviations"], "The Definitive Edition": "", "Definitive Edition": ""}
        self.assertEqual(short_title("Pocket Siege Tactics: The Definitive Edition", abbr),
                         "Pocket Siege Tactics: The Definitive Edition")


class Gamepads(unittest.TestCase):
    """is_gamepad on a made-up /sys/class/input/jsN."""

    def js(self, ids, key_caps):
        root = Path(tempfile.mkdtemp()) / "js0"
        (root / "device/id").mkdir(parents=True)
        vendor, product = ids.split(":")
        (root / "device/id/vendor").write_text(vendor + "\n")
        (root / "device/id/product").write_text(product + "\n")
        (root / "device/capabilities").mkdir()
        (root / "device/capabilities/key").write_text(key_caps + "\n")
        return root

    PAD = "7cdb000000000000 0 0 0 0"  # xpad: BTN_SOUTH (0x130) and friends
    KEYBOARD = "ffff00000000 0 0 0 0"  # a keyboard receiver's joystick device: BTN_TRIGGER.. only

    def test_any_gamepad(self):
        self.assertTrue(is_gamepad(self.js("2dc8:310a", self.PAD), []))
        self.assertFalse(is_gamepad(self.js("3434:d026", self.KEYBOARD), []))

    def test_listed_devices_only(self):
        self.assertTrue(is_gamepad(self.js("2dc8:310a", self.PAD), ["2DC8:310A"]))
        self.assertFalse(is_gamepad(self.js("2dc8:301c", self.PAD), ["2dc8:310a"]))
        self.assertTrue(is_gamepad(self.js("3434:d026", self.KEYBOARD), ["3434:d026"]))  # listed wins

    def test_missing_device(self):
        self.assertFalse(is_gamepad(Path(tempfile.mkdtemp()) / "js9", []))
