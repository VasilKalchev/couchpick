"""Finding games, launching them, and telling whether one is already running."""

import configparser
import json
import os
import re
import shlex
import shutil
import subprocess
import struct
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from .artwork import cached_path
from .config import HOME, RECENT_FILE, XDG_CACHE, XDG_CONFIG, XDG_DATA, read_json, write_json


@dataclass
class Game:
    key: str  # stable id, used for "recently played"
    title: str
    source: str  # Native / Bottles / Epic
    argv: list
    cwd: str | None = None
    icon: str | None = None  # theme icon name or file path
    art_wide: str | None = None  # landscape cover image path
    art_tall: str | None = None  # portrait cover image path
    tall_url: str | None = None  # where to fetch a portrait cover if none is cached
    tall_fits: bool = True  # the poster is roughly 2:3 (Epic's are not always)
    pick_tall: str | None = None  # poster chosen by hand in the game's settings
    pick_wide: str | None = None  # thumbnail chosen by hand
    art_urls: list = field(default_factory=list)  # every image URL the launcher knows for it
    # used by the "already in a game" check (native games only)
    match_paths: list = field(default_factory=list)
    flatpak_id: str | None = None


def _data_dirs():
    system = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    dirs = [XDG_DATA, *(Path(d) for d in system if d),
            XDG_DATA / "flatpak/exports/share", Path("/var/lib/flatpak/exports/share")]
    return list(dict.fromkeys(dirs))


# Exec= field codes: the menu passes no files or URLs
_FIELD_CODES = {"%f", "%F", "%u", "%U", "%i", "%c", "%k", "%d", "%D", "%n", "%N", "%v", "%m"}


def _parse_exec(exec_line):
    try:
        parts = shlex.split(exec_line)
    except ValueError:
        return None
    return [p.replace("%%", "%") for p in parts if p not in _FIELD_CODES] or None


def find_native(cfg):
    excluded = set(cfg["exclude_desktop"])
    seen, games = set(), []
    for base in _data_dirs():
        appdir = base / "applications"
        if not appdir.is_dir():
            continue
        for path in sorted(appdir.rglob("*.desktop")):
            desktop_id = str(path.relative_to(appdir)).replace("/", "-")
            if desktop_id in seen:
                continue
            seen.add(desktop_id)
            if desktop_id in excluded:
                continue
            kf = configparser.ConfigParser(interpolation=None, strict=False)
            kf.optionxform = str
            try:
                kf.read(path, encoding="utf-8")
                e = kf["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError, OSError):
                continue
            if (e.get("Type") != "Application" or "true" in (e.get("NoDisplay"), e.get("Hidden"))
                    or "Game" not in e.get("Categories", "").split(";")):
                continue
            exec_line = e.get("Exec", "")
            # shortcuts that Heroic/Bottles made: those games come from their own lists
            if "heroic://" in exec_line or "bottles" in exec_line.lower():
                continue
            argv = _parse_exec(exec_line)
            if not argv:
                continue
            cwd = e.get("Path") or None
            flatpak_id = e.get("X-Flatpak")
            match_paths = []
            if not flatpak_id:
                prog = shutil.which(argv[0]) or argv[0]
                if os.path.isabs(prog):
                    match_paths.append(os.path.realpath(prog))
                # a launcher script often execs a binary that lives in Path=
                if cwd and os.path.isabs(cwd) and len(Path(cwd).parts) > 3:
                    match_paths.append(os.path.realpath(cwd) + "/")
            games.append(Game(
                key=f"native:{desktop_id}",
                title=e.get("Name", desktop_id),
                source="Native",
                argv=argv,
                cwd=cwd,
                icon=e.get("Icon"),
                match_paths=match_paths,
                flatpak_id=flatpak_id,
            ))
    return games


def find_bottles(cfg):
    try:
        import yaml
    except ImportError:
        print("couchpick: PyYAML missing, skipping Bottles", file=sys.stderr)
        return []
    hidden = {n.lower() for n in cfg["exclude_bottles"]}
    roots = [
        (HOME / ".var/app/com.usebottles.bottles/data/bottles/bottles",
         ["flatpak", "run", "--command=bottles-cli", "com.usebottles.bottles"]),
        (XDG_DATA / "bottles/bottles", ["bottles-cli"]),
    ]
    games = []
    for root, cli in roots:
        if not root.is_dir() or not shutil.which(cli[0]):
            continue
        # Bottles' Library view links programs to SteamGridDB covers
        thumbs = {}
        try:
            library = yaml.safe_load((root.parent / "library.yml").read_text()) or {}
            for entry in library.values():
                thumb = entry.get("thumbnail") or ""
                bdir = (entry.get("bottle") or {}).get("path")
                if thumb.startswith("grid:") and bdir:
                    thumbs[entry.get("id")] = str(root / bdir / "grids" / thumb[5:])
        except (OSError, yaml.YAMLError, AttributeError):
            pass
        for conf in sorted(root.glob("*/bottle.yml")):
            try:
                data = yaml.safe_load(conf.read_text())
            except (OSError, yaml.YAMLError):
                continue
            bottle = data.get("Name") or conf.parent.name
            for pid, prog in (data.get("External_Programs") or {}).items():
                name = prog.get("name")
                if not name or prog.get("removed") or name.lower() in hidden:
                    continue
                exe_stem = Path(prog.get("executable") or "").stem
                icons = (conf.parent / "icons" / f"{c}.png" for c in (name, exe_stem) if c)
                icon = next((str(f) for f in icons if f.is_file()), None)
                tall = thumbs.get(pid)
                games.append(Game(
                    key=f"bottles:{bottle}:{pid}",
                    title=name,
                    source="Bottles",
                    argv=cli + ["run", "-b", bottle, "-p", name],
                    icon=icon,
                    art_tall=tall if tall and os.path.isfile(tall) else None,
                ))
    return games


def find_heroic(cfg):
    roots = [
        (HOME / ".var/app/com.heroicgameslauncher.hgl/config/heroic",
         ["flatpak", "run", "com.heroicgameslauncher.hgl", "--no-gui"]),
        (XDG_CONFIG / "heroic", ["heroic", "--no-gui"]),
    ]
    games = []
    for root, cmd in roots:
        installed_file = root / "legendaryConfig/legendary/installed.json"
        if not installed_file.is_file() or not shutil.which(cmd[0]):
            continue
        try:
            installed = json.loads(installed_file.read_text())
        except (OSError, ValueError):
            continue
        # candidate cover URLs per game: Heroic's library first, then legendary's metadata
        wide_urls, tall_urls = {}, {}
        try:
            lib = json.loads((root / "store_cache/legendary_library.json").read_text())
            for item in lib.get("library", []):
                a = item.get("app_name")
                wide_urls.setdefault(a, []).append(item.get("art_cover"))
                tall_urls.setdefault(a, []).append(item.get("art_square"))
        except (OSError, ValueError, AttributeError):
            pass
        for app in installed:
            try:
                meta = json.loads((root / f"legendaryConfig/legendary/metadata/{app}.json").read_text())
                for img in meta["metadata"].get("keyImages", []):
                    if img.get("type") == "DieselGameBox":
                        wide_urls.setdefault(app, []).append(img.get("url"))
                    elif img.get("type") == "DieselGameBoxTall":
                        tall_urls.setdefault(app, []).append(img.get("url"))
            except (OSError, ValueError, KeyError, AttributeError):
                pass

        def cached(urls):
            for url in urls:
                if not url:
                    continue
                f = cached_path(url)
                for f in (root / "images-cache" / f.name, f):
                    if f.is_file():
                        return str(f)
            return None

        for app, info in installed.items():
            if info.get("is_dlc"):
                continue
            tall, wide = tall_urls.get(app, []), wide_urls.get(app, [])
            games.append(Game(
                key=f"epic:{app}",
                title=info.get("title", app),
                source="Epic",
                argv=cmd + [f"heroic://launch?appName={app}&runner=legendary"],
                art_wide=cached(wide),
                art_tall=cached(tall),
                tall_url=next((u for u in tall if u), None),
                art_urls=list(dict.fromkeys(u for u in tall + wide if u)),
            ))
    return games


def find_games(cfg):
    games = []
    for finder in (find_native, find_bottles, find_heroic):
        try:
            games += finder(cfg)
        except Exception as e:  # one broken source must not kill the menu
            print(f"couchpick: {finder.__name__} failed: {e}", file=sys.stderr)
    hidden = {t.lower() for t in cfg["exclude_titles"]}
    return [g for g in games if g.title.lower() not in hidden]


def short_title(title, abbreviations):
    """GTA instead of Grand Theft Auto and so on, longest phrase first, whole words only."""
    for phrase in sorted(abbreviations, key=len, reverse=True):
        short = abbreviations[phrase]
        if not short:  # "" in config.toml switches a built-in one off
            continue
        # an acronym takes the number that follows it: RDR2, CS2
        glue = r"(?:\s+(?=\d))?" if short.isupper() else ""
        title = re.sub(rf"(?<!\w){re.escape(phrase)}(?!\w){glue}", short, title, flags=re.I)
    return re.sub(r"\s{2,}", " ", title).strip()


# ---- "already in a game?": one cheap pass over /proc, before Qt loads ----


def game_running(games):
    me = os.getpid()
    paths = [p for g in games for p in g.match_paths]
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == me:
            continue
        try:
            with open(f"/proc/{pid}/comm") as f:
                comm = f.read().strip()
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                args = f.read().split(b"\0")
        except OSError:
            continue
        if comm == "wineserver":  # Bottles, Heroic, Proton: all Windows games
            return f"wineserver (pid {pid})"
        if b"SteamLaunch" in args:
            return f"Steam game (pid {pid})"
        if not paths:
            continue
        candidates = [a.decode(errors="replace") for a in args[:3] if a]
        try:
            candidates.append(os.readlink(f"/proc/{pid}/exe"))
        except OSError:
            pass
        for c in candidates:
            c = os.path.realpath(c) if os.path.isabs(c) else c
            for p in paths:
                if c == p or (p.endswith("/") and c.startswith(p)):
                    return f"{c} (pid {pid})"
    flatpak_ids = {g.flatpak_id for g in games if g.flatpak_id}
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / ".flatpak"
    if flatpak_ids and runtime.is_dir():
        for info in runtime.glob("*/info"):
            try:
                text = info.read_text()
            except OSError:
                continue
            for fid in flatpak_ids:
                if f"name={fid}\n" in text:
                    return f"flatpak {fid}"
    return None


# ---- recently played ----


def load_recent():
    return read_json(RECENT_FILE)


def sort_games(games, cfg, recent):
    """In place, by cfg["sort"]: recent (last played first), name, or custom (cfg["order"];
    games not in it yet go after, most recent first)."""
    games.sort(key=lambda g: (-recent.get(g.key, 0), g.title.lower()))
    if cfg["sort"] == "name":
        games.sort(key=lambda g: g.title.lower())
    elif cfg["sort"] == "custom":
        pos = {k: i for i, k in enumerate(cfg["order"])}
        games.sort(key=lambda g: pos.get(g.key, len(pos)))


def save_recent(key):
    recent = load_recent()
    recent[key] = time.time()
    try:
        write_json(RECENT_FILE, recent)
    except OSError:
        pass


# runs the game and, if it fails, writes its exit status to $COUCHPICK_STATUS for the menu to show
_STATUS_WRAPPER = '"$@"; s=$?; [ "$s" -ne 0 ] && echo "$s" > "$COUCHPICK_STATUS"; exit "$s"'


def launch(game):
    """Start the game in its own transient systemd unit so it outlives the menu.
    Returns a file that appears, holding the exit status, if the game fails."""
    cwd = game.cwd if game.cwd and os.path.isdir(game.cwd) else str(HOME)
    unit = f"couchpick-game-{int(time.time())}"
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    status = Path(runtime) / f"{unit}.status"
    status.unlink(missing_ok=True)
    argv = ["sh", "-c", _STATUS_WRAPPER, "sh"] + game.argv
    cmd = ["systemd-run", "--user", "--collect", "--quiet", f"--unit={unit}",
           f"--working-directory={cwd}", f"--setenv=COUCHPICK_STATUS={status}", "--"] + argv
    try:
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, timeout=15)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"couchpick: launch failed, falling back to direct spawn: {e}", file=sys.stderr)
        subprocess.Popen(argv, cwd=cwd, start_new_session=True, env={**os.environ, "COUCHPICK_STATUS": str(status)},
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    save_recent(game.key)
    return status


# ---- joystick device and outputs ----


BTN_GAMEPAD = 0x130  # BTN_SOUTH: the first gamepad button


def is_gamepad(js, devices):
    """js: a /sys/class/input/jsN directory. With devices given ("vendor:product"), one of
    those; otherwise anything with gamepad buttons (keyboard and mouse receivers often add a
    joystick device too, but without them)."""
    try:
        if devices:
            ids = f"{(js / 'device/id/vendor').read_text().strip()}:{(js / 'device/id/product').read_text().strip()}"
            return ids.lower() in {d.lower() for d in devices}
        words = (js / "device/capabilities/key").read_text().split()  # highest word first
    except OSError:
        return False
    bits = struct.calcsize("l") * 8
    word = len(words) - 1 - BTN_GAMEPAD // bits
    return word >= 0 and bool(int(words[word], 16) >> (BTN_GAMEPAD % bits) & 1)


def find_joystick(devices):
    for js in sorted(Path("/sys/class/input").glob("js*")):
        if is_gamepad(js, devices):
            return f"/dev/input/{js.name}"
    return None


# xpad button / axis numbers in the classic joystick API
BTN_A, BTN_B, BTN_X, BTN_Y, BTN_LB, BTN_RB, BTN_BACK, BTN_START, BTN_GUIDE = 0, 1, 2, 3, 4, 5, 6, 7, 8
AXIS_LX, AXIS_LY, AXIS_LT, AXIS_RT, AXIS_HATX, AXIS_HATY = 0, 1, 2, 5, 6, 7
STICK_THRESHOLD = 20000


KWIN_MOVE_SCRIPT = """
const out = workspace.screens.find(o => o.name == %(name)s);
for (const w of workspace.windowList()) {
    if (!out || w.pid != %(pid)d || !w.normalWindow) continue;
    const a = workspace.clientArea(KWin.PlacementArea, out, workspace.currentDesktop);
    const g = w.frameGeometry;
    const wd = Math.min(g.width, a.width), ht = Math.min(g.height, a.height);
    w.frameGeometry = {x: Math.round(a.x + (a.width - wd) / 2), y: Math.round(a.y + (a.height - ht) / 2),
                       width: wd, height: ht};
}
"""


def kwin_move_window(output):
    """Centre this process's window on an output, through a KWin script: on Wayland a window
    cannot place itself. False if KWin cannot be asked."""
    if not shutil.which("gdbus"):
        return False
    path = XDG_CACHE / "couchpick" / "move-window.js"

    def call(obj, method, *args):
        return subprocess.run(["gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", obj,
                               "--method", method, *args], capture_output=True, text=True, timeout=3)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(KWIN_MOVE_SCRIPT % {"name": json.dumps(output), "pid": os.getpid()})
        call("/Scripting", "org.kde.kwin.Scripting.unloadScript", "couchpick-move")  # the last one
        res = call("/Scripting", "org.kde.kwin.Scripting.loadScript", str(path), "couchpick-move")
        sid = res.stdout.strip().strip("(),")
        if res.returncode or not sid.lstrip("-").isdigit() or int(sid) < 0:
            return False
        return call(f"/Scripting/Script{sid}", "org.kde.kwin.Script.run").returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def primary_output():
    """KDE's primary output (priority 1). Qt on Wayland does not know it."""
    if not shutil.which("kscreen-doctor"):
        return None
    try:
        out = subprocess.run(["kscreen-doctor", "-j"], capture_output=True, timeout=5).stdout
        outputs = [o for o in json.loads(out)["outputs"] if o.get("enabled")]
        return min(outputs, key=lambda o: o.get("priority") or 99)["name"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return None
