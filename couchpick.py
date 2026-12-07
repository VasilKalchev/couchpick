#!/usr/bin/python3
"""Fullscreen game picker driven by a gamepad.

Started by systemd (via a udev rule, with --device jsN) when a gamepad appears. Lists native
.desktop games, Bottles programs and Heroic (Epic) games, launches the chosen
one and exits. Exits right away if a game already seems to be running.
"""

import fcntl
import os
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

DEMO = "--demo" in sys.argv  # made-up games in a sandbox of their own: see couchpick/demo.py
if DEMO:
    from couchpick import demo
    demo.sandbox()  # before couchpick.config reads the XDG folders

from couchpick import APP_ID, __version__, artwork  # noqa: E402
from couchpick.config import load_config  # noqa: E402
from couchpick.games import (find_games, find_joystick, game_running, is_gamepad, load_recent,  # noqa: E402
                             primary_output, sort_games)


def arg(name):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv[:-1] else None


def list_pads(devices):
    """Every joystick device, and whether it opens the menu."""
    found = False
    for js in sorted(Path("/sys/class/input").glob("js*")):
        found = True
        d = js / "device"
        ids = ":".join((d / "id" / k).read_text().strip() for k in ("vendor", "product"))
        name = (d / "name").read_text().strip()
        verdict = "opens the menu" if is_gamepad(js, devices) else \
            "not in devices" if devices else "not a gamepad"
        print(f"{js.name:5} {ids}  {name}  ({verdict})")
    if not found:
        print("no joystick devices: turn the pad on")
    return 0


def take_lock():
    """True if no other menu is open (one already up gets the new pad by itself). The lock
    goes with the process."""
    name = "couchpick-demo.lock" if DEMO else "couchpick.lock"
    fd = os.open(Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / name, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def main():
    if "--version" in sys.argv:
        print(f"couchpick {__version__}")
        return 0
    cfg = load_config()
    if "--pads" in sys.argv:
        return list_pads(cfg["devices"])
    device = None if DEMO else arg("--device")  # the joystick device that woke the udev rule
    if device and not cfg["autostart"]:
        return 0  # auto-launch turned off in the settings
    if device and not is_gamepad(Path("/sys/class/input") / Path(device).name, cfg["devices"]):
        return 0  # a keyboard or mouse receiver with a joystick device, or a pad not in "devices"
    if "--list" not in sys.argv and not take_lock():
        print("couchpick: already open")
        return 0
    games = demo.games() if DEMO else find_games(cfg)
    if "--force" not in sys.argv and not DEMO:
        busy = game_running(games)
        if busy:
            print(f"couchpick: a game is running ({busy}), not showing the menu")
            return 0
    if not DEMO:
        artwork.apply_cached(games, cfg)
    if "--list" in sys.argv:
        for g in games:
            print(f"{g.source:8} {g.title}  ->  {shlex.join(g.argv)}")
        return 0
    sort_games(games, cfg, load_recent())
    from couchpick import ui  # Qt loads only past this point
    js = f"/dev/input/{Path(device).name}" if device else find_joystick(cfg["devices"])
    return ui.run(games, js, cfg, None if cfg["screen"] else primary_output())


if __name__ == "__main__":
    sys.exit(main())
