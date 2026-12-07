#!/usr/bin/python3
"""Renders the demo games (couchpick/demo.py) offscreen into data/screenshots/, for the
AppStream metainfo and the README. Run from the repository: make screenshots"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["COUCHPICK_DEMO_DIR"] = tempfile.mkdtemp(prefix="couchpick-shots-")
sys.path.insert(0, str(ROOT))

from couchpick import demo  # noqa: E402

demo.sandbox(sound=False)

from PySide6.QtWidgets import QApplication  # noqa: E402

from couchpick.config import load_config  # noqa: E402
from couchpick.games import sort_games, load_recent  # noqa: E402
from couchpick.ui import Menu  # noqa: E402

OUT = ROOT / "data/screenshots"
W, H = 1920, 1080


def shot(name, view="posters", sel=0, settings=None, **cfg_changes):
    cfg = load_config()
    cfg.update(view=view, **cfg_changes)
    games = demo.games()
    sort_games(games, cfg, load_recent())
    menu = Menu(app, games, None, cfg)
    menu.input = "pad"
    menu.resize(W, H)
    menu.sel = sel
    if settings:
        menu.settings_open, menu.settings_page = True, settings
    menu.relayout()
    menu.grab().save(str(OUT / f"{name}.png"))
    menu.deleteLater()
    print(OUT / f"{name}.png")


app = QApplication([])
OUT.mkdir(parents=True, exist_ok=True)
shot("posters", "posters", sel=1)
shot("thumbnails", "thumbnails", sel=2)
shot("settings", "posters", settings="main")
shot("games", "thumbnails", settings="games")
