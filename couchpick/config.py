"""Paths and settings.

Settings come from three layers: built-in defaults, the hand-written
config.toml, and settings.json, which the in-menu settings screen writes.
"""

import json
import os
import sys
import tomllib
from pathlib import Path

HOME = Path.home()
XDG_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))
XDG_DATA = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local/share"))
XDG_STATE = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state"))
XDG_CACHE = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache"))

CONFIG_FILE = XDG_CONFIG / "couchpick" / "config.toml"
SETTINGS_FILE = XDG_CONFIG / "couchpick" / "settings.json"
OLD_UI_STATE_FILE = XDG_STATE / "couchpick" / "ui.json"
RECENT_FILE = XDG_STATE / "couchpick" / "recent.json"
ART_CACHE = XDG_CACHE / "couchpick" / "art"
SOUND_DIR = XDG_CACHE / "couchpick" / "sounds"

VIEWS = ["posters", "thumbnails"]
SORTS = ["recent", "name", "custom"]
SORT_NAMES = {"recent": "Recently played", "name": "Name", "custom": "Custom"}
UI_SIZES = {"small": 0.85, "medium": 1.0, "large": 1.25, "huge": 1.5}  # name: scale
# what the face buttons are called on the pad; the bottom one always plays, the right one goes back
PAD_LAYOUTS = ["xbox", "nintendo", "playstation"]
PAD_LAYOUT_NAMES = {"xbox": "Xbox (A B X Y)", "nintendo": "Nintendo (B A Y X)", "playstation": "PlayStation"}

DEFAULTS = {
    # "vendor:product" of the gamepad(s) to use; empty: any device with gamepad buttons
    "devices": [],
    # .desktop file ids that have the Game category but are not games
    "exclude_desktop": [
        "steam.desktop",
        "com.heroicgameslauncher.hgl.desktop",
        "com.usebottles.bottles.desktop",
        "net.davidotek.pupgui2.desktop",
        "io.github.antimicrox.antimicrox.desktop",
        "io.github.benjamimgois.goverlay.desktop",
        "kcm_gamecontroller.desktop",
        "net.lutris.Lutris.desktop",
        "io.github.vasilkalchev.couchpick.desktop",  # itself
    ],
    # Bottles program names to hide (case-insensitive)
    "exclude_bottles": ["pwsh", "DigitalArtwork_MiniSoundtrack"],
    # any title to hide, whatever the source (case-insensitive)
    "exclude_titles": [],
    # search names for titles the artwork lookup does not recognise
    "art_names": {},
    # shown on the tiles instead of the long names (when "Short titles" is on)
    "abbreviations": {
        "Grand Theft Auto": "GTA",
        "Red Dead Redemption": "RDR",
        "Call of Duty": "CoD",
        "Need for Speed": "NFS",
        "Metal Gear Solid": "MGS",
        "Final Fantasy": "FF",
        "Kingdom Hearts": "KH",
        "The Elder Scrolls": "TES",
        "Teenage Mutant Ninja Turtles": "TMNT",
        "Counter-Strike": "CS",
        "The Legend of Zelda": "Zelda",
        "The Definitive Edition": "DE",
        "Definitive Edition": "DE",
        "Game of the Year Edition": "GOTY",
    },
    # ---- also changeable from the settings screen (Start button) ----
    "view": "thumbnails",  # posters / thumbnails
    "windowed": False,
    "screen": "",  # output name such as "HDMI-A-1"; empty = KDE's primary
    "sound": "click",  # click / tick / pop / blip / knock / bubble / off
    "sound_volume": 0.4,
    "online_art": True,  # fill in missing covers from Steam, then Wikipedia
    "hidden": [],  # game keys hidden from the settings screen
    "art_pick": {},  # game key -> {"tall": ref, "wide": ref}: images chosen in a game's settings
    "background_art": True,  # art of the selected game behind the tiles
    "background_blur": 4,  # how much: 0 (sharp) to 10
    "sort": "recent",  # recent / name / custom
    "order": [],  # game keys, for the custom order (Games page: X, or drag the grip)
    "short_titles": True,  # use "abbreviations" in titles (tiles without art, settings)
    "ui_size": "medium",  # small / medium / large / huge: tiles and text in the menu
    "pad_layout": "xbox",  # xbox / nintendo / playstation: the button names shown
    "autostart": True,  # open when a pad turns on (the udev rule starts the menu, which then checks this)
}

# keys the settings screen may write
MENU_SETTINGS = ("view", "windowed", "screen", "sound", "sound_volume", "online_art", "hidden", "art_pick",
                 "background_art", "background_blur", "short_titles", "ui_size",
                 "sort", "order", "pad_layout", "autostart")


def read_json(path):
    """The JSON in a file, or {} when it is missing or broken."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def write_json(path, data, **dump_args):
    """Write atomically (through a temporary file). Raises OSError."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, **dump_args))
    tmp.replace(path)


def load_config():
    cfg = {k: v.copy() if isinstance(v, (list, dict)) else v for k, v in DEFAULTS.items()}
    try:
        with open(CONFIG_FILE, "rb") as f:
            user = tomllib.load(f)
    except FileNotFoundError:
        user = {}
    except (OSError, tomllib.TOMLDecodeError) as e:
        print(f"couchpick: bad config {CONFIG_FILE}: {e}", file=sys.stderr)
        user = {}
    for key, value in user.items():
        if key.startswith("extra_") and isinstance(cfg.get(key[6:]), list):
            cfg[key[6:]] += list(value)
        elif isinstance(cfg.get(key), dict) and isinstance(value, dict):
            cfg[key].update(value)  # tables add to the built-in ones
        else:
            cfg[key] = value
    # view/window mode used to live in the state dir
    for key, value in read_json(OLD_UI_STATE_FILE).items():
        if key in ("view", "windowed"):
            cfg[key] = value
    saved = read_json(SETTINGS_FILE)
    cfg.update((k, v) for k, v in saved.items() if k in MENU_SETTINGS)
    if isinstance(cfg["sound"], bool):  # used to be on / off
        cfg["sound"] = "click" if cfg["sound"] else "off"
    if "text_size" in saved:  # the setting used to be "Text size"
        cfg["ui_size"] = saved["text_size"]
    for key, allowed in (("view", VIEWS), ("ui_size", UI_SIZES), ("pad_layout", PAD_LAYOUTS), ("sort", SORTS)):
        if cfg[key] not in allowed:
            cfg[key] = DEFAULTS[key]
    return cfg


def save_settings(cfg):
    try:
        write_json(SETTINGS_FILE, {k: cfg[k] for k in MENU_SETTINGS}, indent=1)
        OLD_UI_STATE_FILE.unlink(missing_ok=True)
    except OSError as e:
        print(f"couchpick: cannot save settings: {e}", file=sys.stderr)
