import subprocess
import sys
import unittest
from pathlib import Path

from couchpick import __version__, demo

SCRIPT = Path(__file__).resolve().parent.parent / "couchpick.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=30)


class Cli(unittest.TestCase):
    def test_version(self):
        self.assertEqual(run("--version").stdout.strip(), f"couchpick {__version__}")

    def test_demo_list(self):
        out = run("--demo", "--list").stdout.splitlines()
        self.assertEqual(len(out), len(demo.GAMES))
        self.assertIn("Switchback Postal", out[0])

    def test_pads(self):
        self.assertEqual(run("--pads").returncode, 0)
