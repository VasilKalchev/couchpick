#!/usr/bin/python3
"""Fullscreen game picker driven by a gamepad.

Started by systemd (via a udev rule) when the gamepad appears. Lists native
.desktop games, Bottles programs and Heroic (Epic) games, launches the chosen
one and exits. Exits right away if a game already seems to be running.
"""

import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from couchpick import artwork  # noqa: E402
from couchpick.config import load_config  # noqa: E402
from couchpick.games import (find_games, find_joystick, game_running, load_recent, primary_output,  # noqa: E402
                         sort_games)


def main():
    cfg = load_config()
    games = find_games(cfg)
    if "--force" not in sys.argv:
        busy = game_running(games)
        if busy:
            print(f"couchpick: a game is running ({busy}), not showing the menu")
            return 0
    artwork.apply_cached(games, cfg)
    if "--list" in sys.argv:
        for g in games:
            print(f"{g.source:8} {g.title}  ->  {shlex.join(g.argv)}")
        return 0
    sort_games(games, cfg, load_recent())
    from couchpick import ui  # Qt loads only past this point
    return ui.run(games, find_joystick(cfg["devices"]), cfg, None if cfg["screen"] else primary_output())


if __name__ == "__main__":
    sys.exit(main())
