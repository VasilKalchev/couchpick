"""Open-source games, with posters made from their own art, for screenshots, tests and trying
the menu out.

`couchpick --demo` shows them in a sandbox of its own (settings, play history and cache under
$COUCHPICK_DEMO_DIR, by default $XDG_RUNTIME_DIR/couchpick-demo), so the real ones are not
touched. Playing a game runs `true`. The posters (data/demo-art/, made by tools/demo_art.py) are
only in the source tree, not in the package: without them every tile shows the game's icon.
Their credits and licenses: data/demo-art/CREDITS.md
"""

import json
import os
import re
import time
from pathlib import Path

ART = Path(__file__).resolve().parent.parent / "data/demo-art"

# title, source, played (days ago, None: never), has a poster, two colours for its icon (shown
# while the poster loads, or when it is not there)
GAMES = [
    ("0 A.D.", "Native", 0.1, True, "#3b2a14", "#e8c66a"),
    ("Veloren", "Native", 1, True, "#16341f", "#7fd0e6"),
    ("SuperTuxKart", "Native", 3, True, "#1d2b53", "#ffb35c"),
    ("Battle for Wesnoth", "Native", 5, True, "#2b2218", "#d9c9a3"),
    ("Shattered Pixel Dungeon", "Native", 9, True, "#1b1b22", "#9fb08a"),
    ("Xonotic", "Native", 14, True, "#0b1026", "#5aa0ff"),
    ("Hedgewars", "Native", 20, True, "#2a0b45", "#ff7ad9"),
    ("Unvanquished", "Native", 31, True, "#071a24", "#3fe0ff"),
    ("Freedoom", "Native", None, True, "#2a0d08", "#ff6a3d"),
    ("Naev", "Native", None, True, "#0b1026", "#ffb35c"),
    ("Unknown Horizons", "Native", None, True, "#14283d", "#f2e8cf"),
    ("MegaGlest", "Native", None, True, "#16261b", "#e8c66a"),
    ("Flare", "Native", None, True, "#2a1208", "#ffa23d"),
]

SIZES = {"tall": (600, 900), "wide": (1280, 720)}


def sandbox(sound=True):
    """Point the XDG folders at the demo's own, before couchpick.config is imported. sound: off
    for the tests and screenshots, which run in throwaway folders of their own."""
    root = Path(os.environ.get("COUCHPICK_DEMO_DIR")
                or Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "couchpick-demo")
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        os.environ[var] = str(root / var.split("_")[1].lower())
    os.environ["XDG_DATA_HOME"] = str(root / "data")  # no real .desktop games, Bottles or Heroic
    settings = root / "config/couchpick/settings.json"
    if not settings.exists():
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps({"online_art": False} if sound else {"online_art": False, "sound": "off"}))
    return root


def key(title):
    return "demo:" + re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def games(art_dir=None):
    """The demo games, their icons written to art_dir (by default the sandbox cache), and their
    play history written where the menu reads it, so "Recently played" has an order."""
    from .config import RECENT_FILE, XDG_CACHE, write_json
    from .games import Game
    art_dir = Path(art_dir or XDG_CACHE / "couchpick/demo-art")
    art_dir.mkdir(parents=True, exist_ok=True)
    now, recent, out = time.time(), {}, []
    for title, source, played, poster, c1, c2 in GAMES:
        g = Game(key=key(title), title=title, source=source, argv=["true"])
        slug = g.key[5:]
        icon = art_dir / f"{slug}-icon.svg"  # what a tile without art shows, as for real games
        icon.write_text(icon_svg(title, c1, c2))
        g.icon = str(icon)
        for kind in SIZES:
            path = ART / f"{slug}-{kind}.jpg"
            if poster and path.exists():
                setattr(g, f"art_{kind}", str(path))
        if played is not None:
            recent[g.key] = now - played * 86400
        out.append(g)
    write_json(RECENT_FILE, recent)
    return out


# ---- art -------------------------------------------------------------------------------


def _mix(a, b, t):
    pa, pb = (int(a[i:i + 2], 16) for i in (1, 3, 5)), (int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


def icon_svg(title, c1, c2):
    """A game's own icon: its initial on a rounded square."""
    letter = next((c for c in title if c.isalnum()), "?").upper()
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{_mix(c2, "#ffffff", 0.15)}"/>
      <stop offset="1" stop-color="{_mix(c2, c1, 0.55)}"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="112" height="112" rx="28" fill="url(#g)"/>
  <text x="64" y="88" text-anchor="middle" font-family="sans-serif" font-weight="bold" font-size="68"
        fill="{_mix(c1, "#000000", 0.3)}">{letter}</text>
</svg>
'''
