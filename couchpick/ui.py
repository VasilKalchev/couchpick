"""The fullscreen menu (PySide6). Imported only when the menu is actually shown."""

import errno
import hashlib
import os
import signal
import socket
import struct
import sys
import threading
import time

from PySide6.QtCore import QEvent, QFileSystemWatcher, QObject, QPointF, QRectF, QSize, QSocketNotifier, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from . import APP_ID, __version__, artwork
from .config import PAD_LAYOUT_NAMES, PAD_LAYOUTS, SORT_NAMES, SORTS, UI_SIZES, VIEWS, save_settings
from .games import (AXIS_HATX, AXIS_HATY, AXIS_LT, AXIS_LX, AXIS_LY, AXIS_RT, BTN_A, BTN_B, BTN_BACK, BTN_LB, BTN_RB,
                    BTN_START, BTN_X, BTN_Y, STICK_THRESHOLD, find_joystick, kwin_move_window, launch, load_recent,
                    primary_output, short_title, sort_games)
from .paint import (ACCENT, BG, BLUR_LEVELS, DIM, ERROR, FG, Layout, blurred, draw_art, draw_shape, focus_glow, font,
                    glow_color, gradient, wrap_lines)
from .sound import SOUNDS, sound_file

SOURCE_NAMES = {"Epic": "Heroic (Epic)", "Bottles": "Bottles", "Native": "Native"}
HOLD_TO_CLOSE = 0.8  # seconds B (or Esc) is held on the games to close the menu
SPLASH_MAX = 4.0  # seconds "Starting" stays up when the game's window does not take over first
SOURCE_ICON_NAMES = {
    "Epic": ["com.heroicgameslauncher.hgl", "heroic"],
    "Bottles": ["com.usebottles.bottles", "bottles"],
    "Native": ["input-gaming", "applications-games"],
}

# footer hint buttons per input. False: not shown; None (mouse): a clickable button with the label in it
HINT_GLYPHS = {
    "pad": {"START": "≡", "LBRB": "LB RB", "LR": "‹›", "UD": "↕"},
    "keys": {"A": "Enter", "B": "Esc", "X": "V", "Y": "F11", "START": "S", "LBRB": "Shift ← →",
             "LR": "← →", "UD": "↑ ↓"},
    "mouse": {"A": None, "B": None, "X": None, "Y": None, "START": None, "LBRB": False, "LR": False, "UD": False},
}


# the face buttons by position (bottom, right, left, top = A, B, X, Y in the joystick's numbering):
# their name on each kind of pad, and colour. PlayStation's shapes are drawn, not written.
FACE_BUTTONS = {
    "xbox": {"A": ("A", "#57ab5a"), "B": ("B", "#e5534b"), "X": ("X", "#4c8dd6"), "Y": ("Y", "#d4a72c")},
    "nintendo": {"A": ("B", "#5d6375"), "B": ("A", "#5d6375"), "X": ("Y", "#5d6375"), "Y": ("X", "#5d6375")},
    "playstation": {"A": ("cross", "#5b7fd6"), "B": ("circle", "#d9544f"), "X": ("square", "#c77bb8"),
                    "Y": ("triangle", "#3fa58e")},
}
SHAPES = ("cross", "circle", "square", "triangle")


KEY_BUTTONS = {Qt.Key_Return: BTN_A, Qt.Key_Enter: BTN_A, Qt.Key_Space: BTN_A, Qt.Key_Escape: BTN_B,
               Qt.Key_Q: BTN_B, Qt.Key_Backspace: BTN_B, Qt.Key_F11: BTN_Y, Qt.Key_V: BTN_X, Qt.Key_Tab: BTN_X,
               Qt.Key_S: BTN_START, Qt.Key_Menu: BTN_START}
KEY_MOVES = {Qt.Key_Left: "left", Qt.Key_Right: "right", Qt.Key_Up: "up", Qt.Key_Down: "down"}
KEY_PAGES = {Qt.Key_PageUp: -1, Qt.Key_PageDown: 1, Qt.Key_Home: -10 ** 6, Qt.Key_End: 10 ** 6}  # see page()
KIND_NAMES = {"tall": "Poster", "wide": "Thumbnail"}
PANEL = QColor("#171a21")


def grid_step(s, d, n, cols):
    """Index s moved one step in direction d on a grid of n items, cols wide."""
    if d == "left":
        return max(0, s - 1)
    if d == "right":
        return min(n - 1, s + 1)
    if d == "up":
        return s - cols if s >= cols else s
    if s + cols < n:
        return s + cols
    return n - 1 if s // cols < (n - 1) // cols else s  # down to the last tile of a short final row


def clamp(i, n):
    return max(0, min(n - 1, i))


class Fetcher(QObject):
    found = Signal(str, str, str)  # game key, "tall"/"wide", local file
    done = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.running = 0  # worker threads still going, counted on the UI thread
        self.done.connect(self._finished)

    def start(self, jobs):
        """jobs: callables taking an on_found(key, kind, path) callback; run one after another."""
        def work():
            try:
                for job in jobs:
                    try:
                        job(self.found.emit)
                    except Exception as e:
                        print(f"couchpick: artwork job failed: {e}", file=sys.stderr)
            finally:
                self.done.emit()
        self.running += 1
        threading.Thread(target=work, daemon=True).start()

    def _finished(self):
        self.running -= 1


class Picker(QObject):
    """Image candidates for the game settings' picker, from a worker thread."""
    found = Signal(int, str, str)  # request id, ref (URL or file), local file
    done = Signal(int)


def art(game, kind):
    """The image to show: chosen by hand, else the automatic one."""
    return getattr(game, f"pick_{kind}") or getattr(game, f"art_{kind}")




class Menu(QWidget):
    def __init__(self, app, games, js_path, cfg):
        super().__init__()
        self.app = app
        self.cfg = cfg
        self.all_games = games
        self.games = self.shown_games()
        self.by_key = {g.key: g for g in games}
        self.sel = 0
        self.scroll = 0.0
        self.cache = {}
        self.badges = {}
        self.source_icons = {}
        for src, names in SOURCE_ICON_NAMES.items():
            icon = next((QIcon.fromTheme(n) for n in names if not QIcon.fromTheme(n).isNull()), None)
            if icon:
                self.source_icons[src] = icon
        self.held = None  # direction currently held on stick/hat
        self.axes = {}
        self.repeat = QTimer(self)
        self.repeat.timeout.connect(self._repeat)
        self.settings_open = False
        self.settings_page = "main"  # "game": one game's settings, "pick": image picker
        self.set_sel = 0
        self.set_game = 0  # index in all_games of the settings' Game line
        self.games_sel = 0  # the show / hide list
        self.games_grab = False  # X pressed: up/down move the selected game
        self.choice = None  # the list of values A opened on a settings line
        self.drag_game = None  # index of the game dragged by its grip with the mouse
        self.games_rows = []  # (row rect, index) as painted, for dragging
        self.games_grips = []  # (grip rect, index)
        self.games_top = 0  # its first visible row
        self.games_rows_visible = 1
        self.game_key = None  # the game whose settings are open
        self.game_sel = 0
        self.short = {g.key: short_title(g.title, cfg["abbreviations"]) for g in games}
        self.backdrops = {}
        self.glow_colors = {}  # pixmap cache key -> its glow colour
        self.target_screen = None  # where the menu is meant to be (set before it is shown)
        # backdrops cross-fade: the one fading out, the one fading in, and since when
        self.bg_old = None
        self.bg_new = None
        self.bg_t0 = 0.0
        self.fade_timer = QTimer(self)
        self.fade_timer.setInterval(16)
        self.fade_timer.timeout.connect(self.update)
        self.sizes = {}  # image file -> QSize
        # mouse: what was painted where, as (rect, click, hover), last on top
        self.hits = []
        self.wheel = 0
        self.last_mouse = None
        self.pointer_hidden = False
        self.setMouseTracking(True)
        self.input = "pad" if js_path else "keys"  # what the footer hints are drawn for
        self.picker = Picker(self)
        self.picker.found.connect(self._pick_found)
        self.picker.done.connect(self._pick_done)
        self.pick_req = 0
        self.pick_kind = "tall"
        self.pick_refs = [None]  # None = automatic
        self.pick_paths = {}
        self.pick_ratio = {}
        self.pick_sel = 0
        self.pick_top = 0
        self.pick_cols = 1
        self.pick_moved = False
        self.pick_busy = False
        self.pick_cache = {}
        self.hold_t0 = None  # when B / Esc went down on the games: held long enough, the menu closes
        self.hold_timer = QTimer(self)  # repaints the B button filling up while held
        self.hold_timer.setInterval(16)
        self.hold_timer.timeout.connect(self._hold_step)
        self.triggers = {}  # LT / RT: pressed or not, so a press pages once
        # Back held: LB / RB jump to the screen on the left / right. Back's own action waits for
        # its release (except the hold to close on the games, which a jump cancels)
        self.back = None  # None: up; else {"deferred": its action waits, "combo": a jump was made}
        self.launching = None  # {"game", "status", "t0", "error"} while "Starting" is shown
        # text too long for its place scrolls (see draw_marquee); the timer runs only while some does
        self.marquees, self.marquees_drawn, self.marquee_rects = {}, {}, {}
        self.marquee_timer = QTimer(self)
        self.marquee_timer.setInterval(16)
        self.marquee_timer.timeout.connect(self._marquee_step)
        self.launch_timer = QTimer(self)
        self.launch_timer.setInterval(250)  # only while "Starting" is up, a few seconds at most
        self.launch_timer.timeout.connect(self._launch_check)
        self.sections = {}  # settings row index -> heading drawn above it
        self.list_top = 0  # settings: y offset of the rows when they do not all fit
        self.tick = None
        self._init_sound()
        self.fetcher = Fetcher(self)
        self.fetcher.found.connect(self._art_found)
        self.fetcher.done.connect(self.update)
        self.js_fd = None
        self.notifier = None
        # started by udev (systemd sets INVOCATION_ID): the pad going to sleep closes the menu.
        # Started by hand: keep running and wait for the pad to come (back).
        self.close_on_disconnect = "INVOCATION_ID" in os.environ
        self.open_retries = 0
        self.dev_watcher = QFileSystemWatcher(["/dev/input"], self)  # inotify, no polling
        self.dev_watcher.directoryChanged.connect(self._devices_changed)
        if js_path:
            self._open_js(js_path)
        self.setWindowTitle("Games")
        self.setMinimumSize(640, 400)
        self.lay = Layout(cfg["view"], 1280, 720, self.ui_scale())
        self._check_tall_fit()
        missing = artwork.apply_picks(games, cfg)
        if missing:  # chosen images whose cached copy is gone
            self.fetcher.start([lambda cb, m=m: cb(m[0], f"pick_{m[1]}", artwork.download(m[2])) for m in missing])
        if cfg["online_art"]:
            self.fetch_online_art()

    def selected_key(self):
        return self.games[self.sel].key if self.games else None

    def index_of(self, key):
        """Index in all_games of the game with this key (0 if there is none)."""
        return next((i for i, g in enumerate(self.all_games) if g.key == key), 0)

    def shown_games(self):
        hidden = set(self.cfg["hidden"])
        return [g for g in self.all_games if g.key not in hidden]

    def forget_art(self, key):
        self.cache = {k: v for k, v in self.cache.items() if k[0] != key}

    def save_order(self):
        self.cfg["order"] = [g.key for g in self.all_games]
        save_settings(self.cfg)

    def select(self, attr, value):
        """Move a cursor (an attribute holding an index), with a tick. True if it moved."""
        if value == getattr(self, attr):
            return False
        setattr(self, attr, value)
        self.play_tick()
        return True

    def ui_scale(self):
        return UI_SIZES.get(self.cfg["ui_size"], 1.0)

    def font_px(self, base, lo, hi):
        """A pixel size from the window height, within lo..hi, times the Size setting."""
        return int(max(lo, min(hi, base)) * self.ui_scale())

    # ---- sound ------------------------------------------------------------
    def _init_sound(self):
        try:
            from PySide6.QtMultimedia import QSoundEffect
        except ImportError:
            return
        self.tick = QSoundEffect(self)
        self.set_sound(self.cfg["sound"])

    def set_sound(self, name):
        """Load the sound the cursor makes (or none)."""
        if not self.tick or name not in SOUNDS:
            return
        try:
            self.tick.setSource(QUrl.fromLocalFile(str(sound_file(name))))
        except OSError as e:
            print(f"couchpick: cannot write sound: {e}", file=sys.stderr)
            return
        self.tick.setVolume(float(self.cfg["sound_volume"]))

    def play_tick(self):
        if self.tick and self.cfg["sound"] in SOUNDS:
            self.tick.play()

    # ---- artwork ----------------------------------------------------------
    def _check_tall_fit(self):
        """Epic's "tall" art is sometimes nearly square; such posters get replaced from online."""
        for g in self.all_games:
            if g.art_tall:
                size = QImageReader(g.art_tall).size()
                if size.isValid() and size.height():
                    ratio = size.width() / size.height()
                    g.tall_fits = 0.55 < ratio < 0.8

    def fetch_online_art(self):
        jobs = []
        # Epic posters Heroic has not cached: straight from Epic's CDN
        for g in self.all_games:
            if not g.art_tall and g.tall_url:
                jobs.append(lambda cb, g=g: cb(g.key, "tall", artwork.download(g.tall_url)))
        wanted = []
        for g in self.all_games:
            kinds = []
            if (not g.art_tall or not g.tall_fits) and not g.pick_tall:
                kinds.append("tall")
            if not g.art_wide and not g.pick_wide:
                kinds.append("wide")
            if kinds:
                wanted.append((g.key, artwork.search_term(g, self.cfg), kinds))
        if wanted:
            jobs.append(lambda cb: artwork.fetch_missing(wanted, cb))
        if jobs:
            self.fetcher.start(jobs)

    def _art_found(self, key, kind, path):
        game = self.by_key.get(key)
        if not game:
            return
        setattr(game, kind if kind.startswith("pick_") else f"art_{kind}", path)
        if kind == "tall":
            game.tall_fits = True
        self.forget_art(key)
        self.update()

    def pixmap_for(self, game, w, h, reserve=0):
        """reserve: height at the bottom covered by the title band; art that does not fill
        the tile is fitted above it so nothing important hides behind the title."""
        key = (game.key, int(w), int(h), int(reserve))
        if key in self.cache:
            return self.cache[key]
        kinds = ["tall", "wide"] if h > w else ["wide", "tall"]
        pm = None
        for kind in kinds:
            pm = self.image_pixmap(art(game, kind), w, h, reserve)
            if pm:
                break
        if pm is None and game.icon:
            icon = QIcon(game.icon) if os.path.isabs(game.icon) else QIcon.fromTheme(game.icon)
            if not icon.isNull():
                size = int(min(w, h) * 0.45)
                pm = ("icon", icon.pixmap(size, size))
        self.cache[key] = pm
        return pm

    def image_pixmap(self, path, w, h, reserve=0):
        """("art", pixmap) filling w x h: cropped when the shape is close, else letterboxed."""
        src = QPixmap(path) if path else QPixmap()
        if src.isNull():
            return None
        fit = (src.width() / src.height()) / (w / h)
        if 0.8 < fit < 1.25:
            return "art", src.scaled(int(w), int(h), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        return "art", self.letterbox(src, int(w), int(h), int(reserve))

    @staticmethod
    def letterbox(src, w, h, reserve=0):
        """Art with the wrong shape: blurred stretched copy behind, whole image in front."""
        out = QPixmap(w, h)
        out.fill(BG)
        p = QPainter(out)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        blur = src.scaled(24, 24, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        blur = blur.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        p.drawPixmap(0, 0, blur, (blur.width() - w) // 2, (blur.height() - h) // 2, w, h)
        p.fillRect(0, 0, w, h, QColor(0, 0, 0, 90))
        area_h = max(1, h - reserve)
        front = src.scaled(w, area_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap((w - front.width()) // 2, (area_h - front.height()) // 2, front)
        p.end()
        return out

    def badge(self, source, size):
        """The launcher's icon in greyscale, transparency kept."""
        key = (source, size)
        if key not in self.badges:
            icon = self.source_icons.get(source)
            pm = None
            if icon:
                dpr = self.devicePixelRatioF()
                img = icon.pixmap(QSize(size, size), dpr).toImage().convertToFormat(QImage.Format_ARGB32)
                grey = img.convertToFormat(QImage.Format_Grayscale8).convertToFormat(QImage.Format_ARGB32)
                grey.setAlphaChannel(img.convertToFormat(QImage.Format_Alpha8))
                pm = QPixmap.fromImage(grey)
                pm.setDevicePixelRatio(dpr)
            self.badges[key] = pm
        return self.badges[key]

    # ---- input ------------------------------------------------------------
    def _open_js(self, path):
        try:
            self.js_fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError as e:
            # a new device node gets its permissions from udev a moment after it appears
            if e.errno == errno.EACCES and self.open_retries < 10:
                self.open_retries += 1
                QTimer.singleShot(200, self._devices_changed)
            else:
                print(f"couchpick: cannot open {path}: {e}", file=sys.stderr)
            return
        self.open_retries = 0
        print(f"couchpick: reading {path}", flush=True)
        self.notifier = QSocketNotifier(self.js_fd, QSocketNotifier.Read, self)
        self.notifier.activated.connect(self._read_js)

    def _devices_changed(self, *_):
        if self.js_fd is None:
            path = find_joystick(self.cfg["devices"])
            if path:
                self._open_js(path)

    def _gamepad_gone(self):
        if self.close_on_disconnect:
            self.close_menu("gamepad disconnected")
            return
        print("couchpick: gamepad disconnected, waiting for it", flush=True)
        self.notifier.setEnabled(False)
        self.notifier.deleteLater()
        self.notifier = None
        os.close(self.js_fd)
        self.js_fd = None
        self.axes.clear()
        self.held = None
        self.back = None
        self.repeat.stop()

    def _read_js(self):
        while True:
            try:
                data = os.read(self.js_fd, 8 * 64)
            except BlockingIOError:
                return
            except OSError as e:
                if e.errno in (errno.ENODEV, errno.EIO):
                    self._gamepad_gone()
                return
            if not data:
                self._gamepad_gone()
                return
            self.hide_pointer()
            self.set_input("pad")
            for off in range(0, len(data) - 7, 8):
                _, value, etype, number = struct.unpack_from("<IhBB", data, off)
                if etype & 0x80:  # synthetic initial-state events
                    continue
                if etype & 0x01 and number == BTN_BACK:
                    self._back_button(value == 1)
                elif etype & 0x01 and value == 1 and self.back and number in (BTN_LB, BTN_RB):
                    self.back["combo"] = True
                    self.cancel_hold()
                    self.jump_screen(-1 if number == BTN_LB else 1)
                elif etype & 0x01 and value == 1:
                    self.button(number)
                elif etype & 0x01 and value == 0:
                    self.button_up(number)
                elif etype & 0x02 and number in (AXIS_LT, AXIS_RT):
                    pressed = value > 0  # triggers rest at -32767
                    if pressed and not self.triggers.get(number):
                        self.page(-1 if number == AXIS_LT else 1)
                    self.triggers[number] = pressed
                elif etype & 0x02:
                    self.axes[number] = value
                    self._update_direction()

    def _back_button(self, down):
        if down:
            on_games = not (self.launching or self.choice or self.settings_open)
            self.back = {"deferred": not on_games, "combo": False}
            if on_games:
                self.button(BTN_BACK)  # starts the hold to close
        else:
            back, self.back = self.back, None
            if back and back["deferred"] and not back["combo"]:
                self.button(BTN_BACK)
            self.button_up(BTN_BACK)

    def button(self, n):
        back = n in (BTN_B, BTN_BACK)
        if self.launching:
            if not self.launching["error"]:
                return
            if n == BTN_A and self.launch_retryable():
                self.activate()
            elif n == BTN_X:
                self.hide_failed()
            elif back:
                self.launching = None
                self.update()
        elif self.choice:
            if n == BTN_A:
                self.choice_apply(self.choice["sel"])
            elif back:
                self.close_choice()
            elif n == BTN_START:
                self.choice = None
                self.settings_open = False
            self.update()
        elif self.settings_open:
            self.settings_button(n, back)
            self.update()
        elif n == BTN_A:
            self.activate()
        elif n == BTN_START:
            self.settings_open = True
            self.settings_page = "main"
            self.set_sel = self.list_top = 0
            self.set_game = self.index_of(self.selected_key())
            self.update()
        elif back:
            self.start_hold()  # B is "back" everywhere else: one press too many must not close the menu
        elif n == BTN_Y:
            self.toggle_windowed()
        elif n == BTN_X:
            self.cycle_view()
        elif n in (BTN_LB, BTN_RB):
            self.move_tile(-1 if n == BTN_LB else 1)

    def settings_button(self, n, back):
        """A button on one of the settings pages: A acts, B goes back a page, Start leaves."""
        page = self.settings_page
        if n == BTN_START or (back and page == "main"):
            self.settings_open = False
        elif page == "main":
            if n == BTN_A:
                self.settings_change(0)
        elif page == "pick":
            if n == BTN_A:
                self.choose_pick()
            elif back:
                self.close_picker()
        elif page == "game":
            if n == BTN_A:
                self.game_change(0)
            elif back:
                self.settings_page = "main"
        elif self.games_grab:  # the Games page from here on
            if n == BTN_A or n == BTN_X or back:
                self.games_grab = False  # drop it
        elif n == BTN_A:
            self.toggle_hidden(self.all_games[self.games_sel])
        elif n == BTN_X:
            self.make_custom()  # moving a game switches the order to Custom, starting from this one
            self.games_grab = True
        elif back:
            self.settings_page = "main"

    def button_up(self, n):
        if n in (BTN_B, BTN_BACK):
            self.cancel_hold()

    def start_hold(self):
        if self.hold_t0 is None:
            self.hold_t0 = time.monotonic()
            self.hold_timer.start()
            self.update()

    def cancel_hold(self):
        if self.hold_t0 is not None:
            self.hold_t0 = None
            self.hold_timer.stop()
            self.update()

    def hold_progress(self):
        return 0.0 if self.hold_t0 is None else min(1.0, (time.monotonic() - self.hold_t0) / HOLD_TO_CLOSE)

    def _hold_step(self):
        if self.settings_open or self.launching:
            self.cancel_hold()
        elif self.hold_progress() >= 1:
            self.hold_timer.stop()
            self.close_menu("close held")
        else:
            self.update()

    def _update_direction(self):
        a = self.axes
        x = a.get(AXIS_HATX, 0) or (a.get(AXIS_LX, 0) if abs(a.get(AXIS_LX, 0)) > STICK_THRESHOLD else 0)
        y = a.get(AXIS_HATY, 0) or (a.get(AXIS_LY, 0) if abs(a.get(AXIS_LY, 0)) > STICK_THRESHOLD else 0)
        if abs(x) >= abs(y):
            d = None if x == 0 else ("left" if x < 0 else "right")
        else:
            d = "up" if y < 0 else "down"
        if d != self.held:
            self.hold_direction(d)

    # a held direction moves once, waits, then repeats, a little faster each time: still slow
    # enough to stop on the one you want, and a long list does not take forever
    REPEAT_DELAY = 400  # ms before the first repeat
    REPEAT_FIRST = 150  # ms between the first repeats
    REPEAT_FASTEST = 70  # about 14 a second, reached after some 2.5 seconds
    REPEAT_SPEEDUP = 0.95  # each repeat waits this much of the one before

    def hold_direction(self, d):
        """Start (d) or stop (None) moving in a held direction: stick, d-pad or arrow key."""
        self.held = d
        self.repeat.stop()
        if d:
            self.move(d)
            self.repeat.start(self.REPEAT_DELAY)

    def _repeat(self):
        if not self.held:
            self.repeat.stop()
            return
        self.move(self.held)
        if self.repeat.interval() == self.REPEAT_DELAY:
            self.repeat.setInterval(self.REPEAT_FIRST)
        else:
            self.repeat.setInterval(max(self.REPEAT_FASTEST, round(self.repeat.interval() * self.REPEAT_SPEEDUP)))

    def keyPressEvent(self, ev):
        key, d = ev.key(), KEY_MOVES.get(ev.key())
        self.hide_pointer()
        self.set_input("keys")
        if ev.isAutoRepeat() and KEY_BUTTONS.get(key) == BTN_B:
            return  # a held Esc is a hold, not a stream of "back"
        if key in KEY_PAGES:
            self.page(KEY_PAGES[key])
        elif d and ev.modifiers() & Qt.ShiftModifier and not self.settings_open:
            # Shift+arrows move the selected tile (custom order)
            self.move_tile({"left": -1, "right": 1, "up": -self.lay.cols, "down": self.lay.cols}[d])
        elif d and ev.modifiers() & Qt.ShiftModifier and self.settings_page == "games":
            if d in ("up", "down"):
                self.move_game(self.games_sel, self.games_sel + (1 if d == "down" else -1))
                self.update()
        elif d:
            if not ev.isAutoRepeat():  # the timer repeats it, speeding up (see hold_direction)
                self.hold_direction(d)
        elif key in KEY_BUTTONS:
            self.button(KEY_BUTTONS[key])

    def keyReleaseEvent(self, ev):
        if ev.isAutoRepeat():
            return
        if KEY_BUTTONS.get(ev.key()) == BTN_B:
            self.button_up(BTN_B)
        elif KEY_MOVES.get(ev.key()) and KEY_MOVES[ev.key()] == self.held:
            self.hold_direction(None)

    # ---- mouse ------------------------------------------------------------
    def add_hit(self, rect, click=None, hover=None):
        self.hits.append((QRectF(rect), click, hover))

    def hit_at(self, pos):
        for rect, click, hover in reversed(self.hits):
            if rect.contains(pos):
                return click, hover
        return None, None

    def set_input(self, kind):
        """pad / keys / mouse: the last thing used; the footer shows its buttons."""
        if kind != self.input:
            self.input = kind
            self.update()

    def show_pointer(self):
        if self.pointer_hidden:
            self.unsetCursor()
            self.pointer_hidden = False

    def hide_pointer(self):
        """Fullscreen and driven by pad or keys: no pointer in the way."""
        if not self.cfg["windowed"] and not self.pointer_hidden:
            self.setCursor(Qt.BlankCursor)
            self.pointer_hidden = True

    def mousePressEvent(self, ev):
        self.show_pointer()
        self.set_input("mouse")
        if self.launching:
            if self.launching["error"] and ev.button() == Qt.LeftButton:
                click, _ = self.hit_at(ev.position())
                if click:
                    click()
            return
        if ev.button() in (Qt.RightButton, Qt.BackButton):
            if self.settings_open or self.choice:  # on the games the Close button does it
                self.button(BTN_B)
        elif ev.button() == Qt.LeftButton and self.grip_at(ev.position()) is not None:
            self.drag_game = self.games_sel = self.grip_at(ev.position())
            self.update()
        elif ev.button() == Qt.LeftButton:
            click, _ = self.hit_at(ev.position())
            if click:
                click()
                self.update()

    def grip_at(self, pos):
        """The game whose drag grip is under pos, on the Games page."""
        if self.settings_open and self.settings_page == "games":
            return next((i for r, i in self.games_grips if r.contains(pos)), None)
        return None

    def mouseDoubleClickEvent(self, ev):
        """The second click of a double click: plays a tile; a switch or setting must not flip back."""
        if not self.settings_open:
            self.mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        if self.drag_game is not None:
            self.drag_game = None
            self.update()

    def mouseMoveEvent(self, ev):
        pos = ev.position()
        if self.drag_game is not None:
            over = next((i for r, i in self.games_rows if r.top() <= pos.y() < r.bottom()), None)
            if over is not None and over != self.drag_game:
                self.move_game(self.drag_game, over)
                self.drag_game = over
            self.update()
            self.last_mouse = pos
            return
        # the compositor sends a move when the window appears: only a real move counts
        if self.last_mouse is not None and pos != self.last_mouse:
            self.show_pointer()
            self.set_input("mouse")
            _, hover = self.hit_at(pos)
            if hover:
                hover()
        self.last_mouse = pos

    def wheelEvent(self, ev):
        self.set_input("mouse")
        self.wheel += ev.angleDelta().y()
        while abs(self.wheel) >= 120:
            step = 120 if self.wheel > 0 else -120
            self.wheel -= step
            self.move("up" if step > 0 else "down")

    def tile_click(self, i):
        if i == self.sel:
            self.activate()
        elif self.select("sel", i):
            self.ensure_visible()

    def close_menu(self, reason):
        print(f"couchpick: closing, {reason}", flush=True)
        self.app.quit()

    def closeEvent(self, ev):  # window closed by the compositor / user
        print("couchpick: closing, window closed", flush=True)
        self.app.quit()

    # ---- actions ----------------------------------------------------------
    def move(self, d):
        if self.launching:
            return
        if self.choice or self.settings_open:
            vertical = d in ("up", "down")
            step = 1 if d in ("down", "right") else -1
            page = self.settings_page
            if self.choice:
                if vertical:
                    sel = clamp(self.choice["sel"] + step, len(self.choice["options"]))
                    if sel != self.choice["sel"]:
                        self.choice["sel"] = sel
                        self.play_tick()
            elif page == "pick":
                self.pick_move(d)
            elif page == "games" and vertical and self.games_grab:
                self.move_game(self.games_sel, self.games_sel + step)
            elif page == "games" and vertical:
                self.select("games_sel", clamp(self.games_sel + step, len(self.all_games)))
            elif page == "game" and not vertical:  # poster and thumbnail sit side by side
                self.game_change(step)
            elif page == "main" and vertical:
                self.select("set_sel", clamp(self.set_sel + step, len(self.settings_items())))
            elif page == "main":
                self.settings_change(step)
            self.update()
            return
        if self.games and self.select("sel", grid_step(self.sel, d, len(self.games), self.lay.cols)):
            self.ensure_visible()
            self.update()

    def page(self, step):
        """LT / RT, PageUp / PageDown: a screenful up or down; Home / End pass a huge step."""
        if self.launching or self.choice:
            return
        if self.settings_open and self.settings_page == "games":
            rows = max(1, self.games_rows_visible - 1)
            if self.select("games_sel", clamp(self.games_sel + step * rows, len(self.all_games))):
                self.update()
            return
        if self.settings_open or not self.games:
            return
        lay = self.lay
        if self.cfg["sort"] == "name" and abs(step) < 10 ** 5:
            s = self.letter_jump(step)
        else:
            s = self.sel + step * max(1, lay.visible_rows() - 1) * lay.cols if abs(step) < 10 ** 5 else step
        if self.select("sel", clamp(s, len(self.games))):
            self.ensure_visible()
            self.update()

    def letter_jump(self, step):
        """Name order: the first game of the next letter (step 1), or of this letter and then the
        one before (step -1). Digits and symbols count as one group, "#"."""
        def letter(i):
            c = self.games[i].title.strip()[:1].upper()
            return c if c.isalpha() else "#"
        s, cur = self.sel, letter(self.sel)
        if step > 0:
            while s < len(self.games) - 1 and letter(s) == cur:
                s += 1
            return s
        if s > 0 and letter(s - 1) == cur:  # not at the start of the letter yet: go there
            while s > 0 and letter(s - 1) == cur:
                s -= 1
            return s
        s = max(0, s - 1)
        cur = letter(s)
        while s > 0 and letter(s - 1) == cur:
            s -= 1
        return s

    def activate(self):
        """Launch the selected game behind a "Starting" screen; the menu exits once the game's
        window takes over (or after SPLASH_MAX), or says so if the game fails right away."""
        if not self.games:
            return
        game = self.launching["game"] if self.launching else self.games[self.sel]
        print(f"couchpick: launching {game.title}", flush=True)
        self.cancel_hold()
        self.held = None
        self.repeat.stop()
        self.launching = {"game": game, "status": None, "t0": time.monotonic(), "error": None}
        self.repaint()  # on screen before the launch call blocks for a moment
        self.launching["status"] = launch(game)
        self.launch_timer.start()

    def launch_retryable(self):
        """126 / 127: the command cannot run or is not there; trying again changes nothing."""
        return self.launching["error"] not in ("126", "127")

    def hide_failed(self):
        """Hide the game that did not start (Settings > Games shows it again) and go back."""
        game = self.launching["game"]
        self.launching = None
        if game.key not in self.cfg["hidden"]:
            self.toggle_hidden(game)
        self.update()

    def _launch_check(self):
        state = self.launching
        if not state or state["error"]:
            self.launch_timer.stop()
            return
        status = state["status"]
        if status and status.is_file():
            try:
                code = status.read_text().strip()
                status.unlink()
            except OSError:
                code = "?"
            print(f"couchpick: {state['game'].title} exited with status {code}", flush=True)
            state["error"] = code
            self.launch_timer.stop()
            self.update()
        elif time.monotonic() - state["t0"] >= SPLASH_MAX:
            self.close_menu("game started")

    def changeEvent(self, ev):
        # an arrow key held while the focus goes elsewhere never comes up here: stop it (the pad
        # is read from its device whatever has the focus, so a held stick goes on)
        if ev.type() == QEvent.ActivationChange and not self.isActiveWindow() and self.input == "keys" and self.held:
            self.hold_direction(None)
        # the game's window took the focus: it is up, the menu's job is done
        if ev.type() == QEvent.ActivationChange and self.launching and not self.launching["error"] \
                and not self.isActiveWindow() and time.monotonic() - self.launching["t0"] > 0.3:
            self.close_menu("game window up")
        super().changeEvent(ev)

    # ---- window mode, view, screen ------------------------------------------
    def apply_mode(self):
        if self.cfg["windowed"]:
            self.show_pointer()
            geo = self.home_screen().availableGeometry()
            size = QSize(int(geo.width() * 0.6), int(geo.height() * 0.6))
            if self.isVisible() and self.isFullScreen():
                # KWin animates back to the size and place the window had before fullscreen
                # (set below when it starts fullscreen); a resize now would fight that
                self.showNormal()
                QTimer.singleShot(400, lambda: self.fix_window_size(size))
                return
            self.setWindowState(Qt.WindowNoState)
            self.resize(size)
            self.show()
            QTimer.singleShot(300, self.fix_window_screen)
        else:
            self.hide_pointer()
            if not self.isVisible():  # the size KWin gives back when leaving fullscreen
                geo = self.home_screen().availableGeometry()
                self.resize(int(geo.width() * 0.6), int(geo.height() * 0.6))
            self.showFullScreen()

    def home_screen(self):
        """The screen the menu is meant to be on. Before the window is shown, screen() can
        still be another monitor on Wayland."""
        return self.target_screen or self.screen()

    def fix_window_screen(self):
        """A new window lands where KWin puts it (the active screen), not on the one asked for."""
        target = self.target_screen
        if target and self.isVisible() and not self.isFullScreen() and self.screen() is not target:
            kwin_move_window(target.name())

    def fix_window_size(self, size):
        """After leaving fullscreen KWin gives back the size from before (the user's own, if
        they resized it). Only if that does not fit the screen, show the window again at the
        default size: Wayland windows cannot move themselves, and a resize in place would grow
        it off-centre from its top-left corner."""
        if self.isFullScreen() or not self.isVisible():
            return
        geo = self.home_screen().availableGeometry()
        if self.width() > geo.width() or self.height() > geo.height():
            self.hide()
            self.resize(size)
            self.show()

    def toggle_windowed(self):
        self.cfg["windowed"] = not self.cfg["windowed"]
        save_settings(self.cfg)
        self.apply_mode()

    def cycle_view(self, step=1):
        self.cfg["view"] = VIEWS[(VIEWS.index(self.cfg["view"]) + step) % len(VIEWS)]
        save_settings(self.cfg)
        self.relayout()

    def screen_options(self):
        return [""] + [s.name() for s in self.app.screens()]

    def move_to_screen(self, name):
        target = next((s for s in self.app.screens() if s.name() == name), None)
        if target is None:
            primary = primary_output()
            target = next((s for s in self.app.screens() if s.name() == primary), self.app.primaryScreen())
        if target is self.screen():
            return
        if self.cfg["windowed"] and self.isVisible() and kwin_move_window(target.name()):
            self.target_screen = target  # a window cannot place itself on Wayland: KWin moves it
            return
        self.hide()
        self.target_screen = target
        self.setScreen(target)
        self.apply_mode()

    def jump_screen(self, step):
        """Back + LB / RB: to the screen on the left / right (wrapping round), kept as the
        Screen setting."""
        screens = sorted(self.app.screens(), key=lambda s: (s.geometry().x(), s.geometry().y()))
        if len(screens) < 2 or self.launching:
            return
        cur = self.screen() if self.isVisible() else self.home_screen()
        i = screens.index(cur) if cur in screens else 0
        target = screens[(i + step) % len(screens)]
        self.cfg["screen"] = target.name()
        save_settings(self.cfg)
        self.move_to_screen(target.name())
        self.update()

    # ---- settings screen ----------------------------------------------------
    def settings_items(self):
        """(label, value text, change(step)); step -1/+1 is left/right, 0 is A, which opens the
        list of values (or, for Game and Games, the page they lead to)."""
        cfg = self.cfg
        items = []

        def choice(label, key, values, names, after=None, wrap=True):
            """A setting with a fixed set of values: left/right step through them, A lists them."""
            if cfg[key] in values:
                cur = values.index(cfg[key])
            elif isinstance(cfg[key], (int, float)) and not isinstance(cfg[key], bool):
                cur = min(range(len(values)), key=lambda i: abs(values[i] - cfg[key]))  # nearest step
            else:  # unknown value (a typo in config.toml): show the first
                cur = 0

            def apply(v):
                def f():
                    cfg[key] = v
                    save_settings(cfg)
                    if after:
                        after(v)
                return f
            options = [(n, apply(v)) for v, n in zip(values, names)]

            def change(step):
                if step == 0:
                    self.open_choice(label, options, cur)
                    return
                j = (cur + step) % len(values) if wrap else max(0, min(len(values) - 1, cur + step))
                if j != cur:
                    options[j][1]()
            items.append((label, names[cur], change))

        on_off = ["On", "Off"]
        self.sections = {}

        def section(name):
            self.sections[len(items)] = name
        section("Library")
        choice("Order", "sort", SORTS, [SORT_NAMES[v] for v in SORTS], lambda v: self.apply_sort())

        def open_games(step):
            if step >= 0:
                self.settings_page = "games"
                self.games_sel = self.index_of(self.selected_key())
        n_hidden = len(set(cfg["hidden"]) & set(self.by_key))
        items.append(("Games", f"{len(self.all_games) - n_hidden} shown, {n_hidden} hidden", open_games))
        section("Game art")
        if self.all_games:
            self.set_game %= len(self.all_games)
            g = self.all_games[self.set_game]

            def game(step):  # left/right: another game, A: its settings
                if step == 0:
                    self.open_game(g.key)
                else:
                    self.set_game = (self.set_game + step) % len(self.all_games)
                    self.play_tick()
            items.append(("Game", self.title(g) + ("  (hidden)" if g.key in cfg["hidden"] else ""), game))
        choice("Online artwork", "online_art", [True, False], on_off, lambda v: v and self.fetch_online_art())
        section("Look")
        choice("View", "view", VIEWS, [v.capitalize() for v in VIEWS], lambda v: self.relayout())
        choice("Short titles", "short_titles", [True, False], on_off)
        sizes = list(UI_SIZES)
        choice("Size", "ui_size", sizes, [n.capitalize() for n in sizes], lambda v: self.relayout(),
               wrap=False)
        choice("Background", "background_art", [True, False], ["Game art", "Gradient"])
        if cfg["background_art"]:
            choice("Background blur", "background_blur", BLUR_LEVELS,
                   [str(v) if v else "Off" for v in BLUR_LEVELS], wrap=False)
        section("Display")
        choice("Mode", "windowed", [False, True], ["Fullscreen", "Window"], lambda v: self.apply_mode())
        screens = self.screen_options()
        choice("Screen", "screen", screens, [n or "Main (KDE primary)" for n in screens],
               lambda v: self.move_to_screen(v))
        section("Sound")

        def preview(v):  # let the new sound be heard (QSoundEffect loads it a moment later)
            self.set_sound(v)
            QTimer.singleShot(120, self.play_tick)
        sounds = list(SOUNDS) + ["off"]
        choice("Sound", "sound", sounds, [n.capitalize() for n in sounds], preview)
        volumes = [round(0.1 * i, 1) for i in range(1, 11)]

        def set_volume(v):
            if self.tick:
                self.tick.setVolume(v)
            self.play_tick()
        if cfg["sound"] in SOUNDS:
            choice("Volume", "sound_volume", volumes, [f"{round(v * 100)}%" for v in volumes], set_volume,
                   wrap=False)
        section("Controller")
        choice("Button labels", "pad_layout", PAD_LAYOUTS, [PAD_LAYOUT_NAMES[v] for v in PAD_LAYOUTS])
        choice("Open when a pad turns on", "autostart", [True, False], on_off)
        return items

    # ---- the list of values A opens ---------------------------------------------
    def open_choice(self, label, options, cur):
        self.choice = {"label": label, "options": options, "sel": cur, "cur": cur}

    def choice_apply(self, i):
        options = self.choice["options"]
        self.choice = None
        options[i][1]()
        self.update()

    def choice_hover(self, i):
        if self.choice and i != self.choice["sel"]:
            self.choice["sel"] = i
            self.play_tick()
            self.update()

    def draw_panel(self, p, rect):
        """The settings pages' dark rounded box; clicks on it do not reach what lies under it."""
        p.setPen(Qt.NoPen)
        p.setBrush(PANEL)
        p.drawRoundedRect(rect, 16, 16)
        self.add_hit(rect)

    def hint_font(self):
        """The footer's font size (button hints), set on the painter."""
        return max(14, int(self.lay.footer * 0.24))

    def draw_choice(self, p, anchor):
        """The values of one setting, in a box beside its row; anchor: that row."""
        c = self.choice
        px = self.font_px(self.height() * 0.024, 15, 26)
        row_h = px * 2.1
        f = font(px)
        p.setFont(f)
        fm = p.fontMetrics()
        w = max(fm.horizontalAdvance(t) for t, _ in c["options"]) + px * 4
        w = max(w, px * 10)
        h = row_h * len(c["options"]) + px * 0.8
        x = anchor.right() - w
        y = anchor.center().y() - row_h * (c["sel"] + 0.5) - px * 0.4  # current value next to the row
        y = max(self.lay.margin * 0.5, min(y, self.height() - self.lay.footer - h - self.lay.margin * 0.5))
        box = QRectF(x, y, w, h)
        self.add_hit(QRectF(0, 0, self.width(), self.height() - self.lay.footer), self.close_choice)
        self.add_hit(box)
        p.setPen(QPen(QColor(91, 157, 255, 120), 1.5))
        p.setBrush(QColor("#1f2430"))
        p.drawRoundedRect(box, 12, 12)
        for i, (text, _) in enumerate(c["options"]):
            row = QRectF(box.left() + px * 0.4, box.top() + px * 0.4 + i * row_h, w - px * 0.8, row_h)
            selected = i == c["sel"]
            if selected:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(91, 157, 255, 60))
                p.drawRoundedRect(row, 8, 8)
            f.setBold(selected)
            p.setFont(f)
            p.setPen(FG if selected else DIM)
            p.drawText(row.adjusted(px * 0.8, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, text)
            if i == c["cur"]:
                p.setPen(ACCENT)
                p.drawText(row.adjusted(0, 0, -px * 0.8, 0), Qt.AlignRight | Qt.AlignVCenter, "✓")
            self.add_hit(row, lambda i=i: self.choice_apply(i), lambda i=i: self.choice_hover(i))

    def close_choice(self):
        self.choice = None
        self.update()

    def title(self, game):
        return self.short[game.key] if self.cfg["short_titles"] else game.title

    def toggle_hidden(self, game):
        hidden = set(self.cfg["hidden"])
        hidden ^= {game.key}
        self.cfg["hidden"] = sorted(hidden)
        save_settings(self.cfg)
        self.refilter()

    def refilter(self):
        """Rebuild the visible list from all_games, keeping the selected tile."""
        cur = self.selected_key()
        self.games = self.shown_games()
        keys = [g.key for g in self.games]
        self.sel = keys.index(cur) if cur in keys else min(self.sel, max(0, len(self.games) - 1))
        self.relayout()

    def apply_sort(self):
        cur = self.all_games[self.set_game].key if self.all_games else None
        sort_games(self.all_games, self.cfg, load_recent())
        self.set_game = self.index_of(cur)
        self.refilter()

    def custom_order(self):
        return self.cfg["sort"] == "custom"

    def make_custom(self):
        """Switch the order to Custom, starting from the order on screen."""
        if not self.custom_order():
            self.cfg["sort"] = "custom"
            self.save_order()

    def move_tile(self, step):
        """Move the selected tile `step` places in the grid (custom order only)."""
        if not self.games or not self.custom_order():
            return
        j = clamp(self.sel + step, len(self.games))
        if j == self.sel:
            return
        g, other = self.games[self.sel], self.games[j]
        self.all_games.remove(g)
        at = self.all_games.index(other)
        self.all_games.insert(at + 1 if step > 0 else at, g)  # hidden games keep their places around it
        self.save_order()
        self.games = self.shown_games()
        self.sel = self.games.index(g)
        self.play_tick()
        self.relayout()

    def move_game(self, i, j):
        """Move a game in the list (custom order only)."""
        if not self.custom_order():
            return
        j = clamp(j, len(self.all_games))
        if i == j:
            return
        self.all_games.insert(j, self.all_games.pop(i))
        self.games_sel = j
        self.save_order()
        self.play_tick()
        self.refilter()

    # ---- one game's settings and the image picker ---------------------------
    def open_game(self, key):
        self.game_key = key
        self.game_sel = 0
        self.settings_page = "game"

    def game_items(self):
        """(label, "Chosen by you" / "Automatic", kind): the two images of a game, side by side."""
        picks = self.cfg["art_pick"].get(self.game_key) or {}
        return [(name, "Chosen by you" if picks.get(kind) else "Automatic", kind) for kind, name in KIND_NAMES.items()]

    def game_change(self, step):
        """step 0 (A): open the picker for the selected image; -1 / +1: the other image."""
        if step == 0:
            self.open_picker(self.game_items()[self.game_sel][2])
        else:
            self.select("game_sel", clamp(self.game_sel + step, 2))
        self.update()

    def open_picker(self, kind):
        g = self.by_key[self.game_key]
        self.pick_req += 1
        req = self.pick_req
        self.pick_kind = kind
        self.pick_refs = [None]
        self.pick_paths = {}
        self.pick_ratio = {}
        self.pick_sel = self.pick_top = 0
        self.pick_moved = False
        self.pick_busy = True
        self.pick_cache.clear()
        self.settings_page = "pick"
        cfg = {**self.cfg, "art_pick": {g.key: dict(self.cfg["art_pick"].get(g.key) or {})}}

        def work():
            try:
                artwork.candidates(g, cfg, lambda ref, path: self.picker.found.emit(req, ref, path))
            except Exception as e:
                print(f"couchpick: image search failed: {e}", file=sys.stderr)
            finally:
                self.picker.done.emit(req)
        threading.Thread(target=work, daemon=True).start()

    def close_picker(self):
        self.pick_req += 1  # results still on their way are dropped
        self.pick_busy = False
        self.pick_cache.clear()
        self.settings_page = "game"

    def _pick_found(self, req, ref, path):
        if req != self.pick_req or ref in self.pick_paths:
            return
        size = QImageReader(path).size()
        if not size.isValid() or not size.height():
            return
        cur = self.pick_refs[self.pick_sel]
        self.pick_paths[ref] = path
        self.pick_ratio[ref] = size.width() / size.height()
        target = 2 / 3 if self.pick_kind == "tall" else 16 / 9
        order = {r: i for i, r in enumerate(self.pick_refs)}
        refs = self.pick_refs[1:] + [ref]
        # images of the right shape first, otherwise in the order they came
        refs.sort(key=lambda r: (not 0.8 < self.pick_ratio[r] / target < 1.25, order.get(r, len(order))))
        self.pick_refs = [None] + refs
        chosen = (self.cfg["art_pick"].get(self.game_key) or {}).get(self.pick_kind)
        if not self.pick_moved and ref == chosen:
            cur = ref
        self.pick_sel = self.pick_refs.index(cur)
        self.update()

    def _pick_done(self, req):
        if req == self.pick_req:
            self.pick_busy = False
            self.update()

    def pick_move(self, d):
        if self.select("pick_sel", grid_step(self.pick_sel, d, len(self.pick_refs), self.pick_cols)):
            self.pick_moved = True

    def pick_hover(self, i):
        if i != self.pick_sel:
            self.pick_sel = i
            self.pick_moved = True
            self.update()

    def pick_click(self, i):
        self.pick_sel = i
        self.choose_pick()

    def choose_pick(self):
        g = self.by_key[self.game_key]
        kind = self.pick_kind
        ref = self.pick_refs[self.pick_sel]
        picks = self.cfg["art_pick"].setdefault(g.key, {})
        if ref is None:
            picks.pop(kind, None)
        else:
            picks[kind] = ref
        if not picks:
            del self.cfg["art_pick"][g.key]
        save_settings(self.cfg)
        setattr(g, f"pick_{kind}", self.pick_paths.get(ref))
        self.forget_art(g.key)
        self.close_picker()

    def settings_change(self, step):
        items = self.settings_items()
        self.set_sel = min(self.set_sel, len(items) - 1)
        items[self.set_sel][2](step)
        self.update()

    # ---- layout -----------------------------------------------------------
    def relayout(self):
        self.lay = Layout(self.cfg["view"], self.width(), self.height(), self.ui_scale())
        self.cache.clear()
        self.ensure_visible()
        self.update()

    def ensure_visible(self):
        lay = self.lay
        top = (self.sel // lay.cols) * lay.stride
        bottom = top + lay.stride - lay.gap
        if top < self.scroll:
            self.scroll = top
        elif bottom > self.scroll + lay.view_h:
            self.scroll = bottom - lay.view_h
        rows = (len(self.games) + lay.cols - 1) // lay.cols
        self.scroll = max(0, min(self.scroll, rows * lay.stride - lay.gap - lay.view_h))

    def resizeEvent(self, ev):
        self.relayout()

    # ---- painting -----------------------------------------------------------
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), BG)
        self.hits = []
        if ev.region().boundingRect() == self.rect():  # a full repaint: forget texts no longer drawn
            self.marquees, self.marquees_drawn, self.marquee_rects = self.marquees_drawn, {}, {}
        lay = self.lay
        game = self.launching["game"] if self.launching else self.games[self.sel] if self.games else None
        backdrop = self.backdrop(game) if game and self.cfg["background_art"] else None
        if backdrop is None:  # gradient chosen, or a game without art
            key = ("gradient", self.width(), self.height())
            if key not in self.backdrops:
                self.backdrops[key] = gradient(self.width(), self.height())
            backdrop = self.backdrops[key]
        self.draw_backdrop(p, backdrop)
        if self.launching:
            self.draw_launch(p)
            return
        if not self.games:
            self.draw_empty(p)
        p.save()
        p.setClipRect(QRectF(0, 0, self.width(), self.height() - lay.footer))
        focus = None
        for i, game in enumerate(self.games):
            rect = lay.rect(i, self.scroll)
            if rect.bottom() < 0 or rect.top() > self.height():
                continue
            selected = i == self.sel and not self.settings_open
            self.draw_tile(p, game, rect, selected)
            if selected:
                focus = rect
            if not self.settings_open:
                self.add_hit(rect.intersected(QRectF(0, 0, self.width(), self.height() - lay.footer)),
                             lambda i=i: self.tile_click(i))
        if focus is not None:  # after every tile, so the glow lies over the neighbours too
            self.draw_focus(p, focus, self.tile_radius(focus),
                            self.pixmap_for(self.games[self.sel], focus.width(), focus.height()))
        p.restore()
        if self.settings_open:  # the whole screen steps back, footer too; its text is drawn on top
            p.fillRect(self.rect(), QColor(0, 0, 0, 150))
        self.draw_footer(p)
        if self.settings_open:
            self.draw_settings(p)

    BG_FADE = 0.12  # seconds

    def draw_backdrop(self, p, backdrop):
        """The backdrop, fading in over the previous one when the selection changes."""
        now = time.monotonic()
        if backdrop is not self.bg_new:
            if self.bg_old is not None and self.fade_timer.isActive() and self.bg_new is not None:
                # changed again mid-fade: what is on screen now becomes the one fading out
                mix = QPixmap(self.bg_new.size())
                mp = QPainter(mix)
                mp.drawPixmap(0, 0, self.bg_old)
                mp.setOpacity(min(1.0, (now - self.bg_t0) / self.BG_FADE))
                mp.drawPixmap(0, 0, self.bg_new)
                mp.end()
                self.bg_old = mix
            else:
                self.bg_old = self.bg_new
            self.bg_new = backdrop
            self.bg_t0 = now
            if self.bg_old is not None and self.bg_old.size() == backdrop.size():
                self.fade_timer.start()
            else:  # first frame, or the window was resized: no fade
                self.bg_old = None
        t = (now - self.bg_t0) / self.BG_FADE
        if self.bg_old is None or t >= 1:
            self.fade_timer.stop()
            self.bg_old = None
            p.drawPixmap(0, 0, backdrop)
            return
        t = t * t * (3 - 2 * t)  # ease in and out
        p.drawPixmap(0, 0, self.bg_old)
        p.setOpacity(t)
        p.drawPixmap(0, 0, backdrop)
        p.setOpacity(1.0)

    def backdrop(self, game):
        path = art(game, "wide") or art(game, "tall")
        level = self.cfg["background_blur"]
        key = (path, self.width(), self.height(), level)
        if key not in self.backdrops:
            if len(self.backdrops) > 24:
                self.backdrops = {k: v for k, v in self.backdrops.items() if k[0] == "gradient"}
            self.backdrops[key] = blurred(path, self.width(), self.height(), level)
        return self.backdrops[key]

    def image_size(self, path):
        if path not in self.sizes:
            self.sizes[path] = QImageReader(path).size()
        return self.sizes[path]

    @staticmethod
    def tile_radius(rect):
        return max(6, rect.width() * 0.035)

    def draw_focus(self, p, rect, radius, pm=None):
        """The selected item: light spilling out around it, in the colour of its picture.
        pm: what pixmap_for gave for it."""
        color = ACCENT
        if pm:
            k = pm[1].cacheKey()
            if k not in self.glow_colors:
                if len(self.glow_colors) > 200:
                    self.glow_colors.clear()
                self.glow_colors[k] = glow_color(pm[1])
            color = self.glow_colors[k]
        spread = max(10.0, min(rect.width(), rect.height()) * 0.09)
        img = focus_glow(round(rect.width()), round(rect.height()), round(radius, 1), round(spread, 1), color)
        m = img.width() - round(rect.width())
        p.save()
        outside = QPainterPath()
        outside.addRect(rect.adjusted(-m, -m, m, m))
        inside = QPainterPath()
        inside.addRoundedRect(rect, radius, radius)
        p.setClipPath(outside.subtracted(inside), Qt.IntersectClip)
        p.setCompositionMode(QPainter.CompositionMode_Plus)  # light adds up, it does not paint over
        p.drawImage(QPointF(rect.x() - m / 2, rect.y() - m / 2), img)
        p.restore()

    @staticmethod
    def draw_ring(p, rect, radius):
        """Focus ring that reads from across the room, on any art: a white line hugging the
        item, the accent around it; both grow with the item (about 2 + 5 px on a 1080p poster)."""
        t = max(3.0, min(rect.width(), rect.height()) * 0.018)
        w = max(1.5, t * 0.45)
        p.setBrush(Qt.NoBrush)
        o = 1 + w / 2
        p.setPen(QPen(QColor("white"), w))
        p.drawRoundedRect(rect.adjusted(-o, -o, o, o), radius + o, radius + o)
        o = 1 + w + t / 2
        p.setPen(QPen(ACCENT, t))
        p.drawRoundedRect(rect.adjusted(-o, -o, o, o), radius + o, radius + o)

    def draw_tile(self, p, game, rect, selected):
        radius = self.tile_radius(rect)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        h = int(hashlib.md5(game.title.encode()).hexdigest()[:6], 16)
        base = QColor.fromHsv(h % 360, 90, 70)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0, base.lighter(130))
        grad.setColorAt(1, base.darker(160))
        p.fillRect(rect, grad)
        # art names the game by itself (the footer has the full title); only a tile without art
        # gets a title band, laid out first so its icon is centred above it
        pm = self.pixmap_for(game, rect.width(), rect.height())
        titled = not (pm and pm[0] == "art")
        band_h = 0
        if titled:
            short = min(rect.width(), rect.height() * 16 / 9)
            # read from a sofa: at least about 22 px on a 1080p screen
            px = int(max(18, min(32, short * 0.06), self.height() * 0.0205) * self.ui_scale())
            pad = px * 0.7
            size = int(px * 1.1)
            badge = self.badge(game.source, size)
            text_w = rect.width() - 2 * pad - (size + pad if badge else 0)
            f = font(px, bold=True)  # wrapped at bold widths, so selecting a tile does not re-wrap its title
            p.setFont(f)
            fm = p.fontMetrics()
            lines = wrap_lines(fm, self.title(game), text_w, elide=not selected)  # selected: scrolls instead
            line_h = fm.height()
            band_h = line_h * len(lines) + pad * 1.4
        if pm:
            draw_art(p, rect, pm, rect.top() + (rect.height() - band_h) / 2)
        if not selected:  # the others step back, so the selected one stands out on busy art
            p.fillRect(rect, QColor(0, 0, 0, 60))
        if titled:
            band = QRectF(rect.left(), rect.bottom() - band_h, rect.width(), band_h)
            p.fillRect(band, QColor(0, 0, 0, 165))
            f.setBold(selected)
            p.setFont(f)
            p.setPen(FG if selected else QColor(255, 255, 255, 215))
            y = band.top() + pad * 0.7
            for n, line in enumerate(lines):
                self.draw_marquee(p, QRectF(band.left() + pad, y, text_w, line_h), line, ("tile", n))
                y += line_h
            if badge:
                p.drawPixmap(QRectF(band.right() - pad - size, band.bottom() - pad * 0.7 - line_h / 2 - size / 2,
                                    size, size), badge, QRectF(badge.rect()))
        p.restore()

    MARQUEE_PAUSE = 1.5  # seconds a long text rests at its start before (and between) scrolling
    MARQUEE_SPEED = 2.2  # line heights per second

    def draw_marquee(self, p, rect, text, slot, align=Qt.AlignLeft):
        """One line of text in rect with the painter's font and pen. When too long it scrolls round
        with faded edges instead of losing its end, starting over whenever the text changes."""
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text)
        if tw <= rect.width():
            p.drawText(rect, align | Qt.AlignVCenter, text)
            return
        now = time.monotonic()
        key = (slot, text)
        t0 = self.marquees_drawn.setdefault(key, self.marquees.get(key, now))
        self.marquee_rects[key] = rect.toAlignedRect().adjusted(-2, -2, 2, 2)
        if not self.marquee_timer.isActive():
            self.marquee_timer.start()
        gap = fm.height() * 2.5
        speed = fm.height() * self.MARQUEE_SPEED
        period = self.MARQUEE_PAUSE + (tw + gap) / speed
        x = -max(0.0, (now - t0) % period - self.MARQUEE_PAUSE) * speed
        dpr = self.devicePixelRatioF()
        img = QImage(QSize(max(1, round(rect.width() * dpr)), max(1, round(rect.height() * dpr))),
                     QImage.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        img.fill(Qt.transparent)
        q = QPainter(img)
        q.setRenderHints(p.renderHints())
        q.setFont(p.font())
        q.setPen(p.pen())
        w, h = rect.width(), rect.height()
        for dx in (x, x + tw + gap):
            q.drawText(QRectF(dx, 0, tw + 1, h), Qt.AlignLeft | Qt.AlignVCenter, text)
        fade = min(w / 4, fm.height() * 1.2)
        mask = QLinearGradient(0, 0, w, 0)
        mask.setColorAt(0, QColor(0, 0, 0, 255 if x == 0 else 0))
        mask.setColorAt(fade / w, QColor(0, 0, 0, 255))
        mask.setColorAt(1 - fade / w, QColor(0, 0, 0, 255))
        mask.setColorAt(1, QColor(0, 0, 0, 0))
        q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        q.fillRect(QRectF(0, 0, w, h), mask)
        q.end()
        p.drawImage(rect.topLeft(), img)

    def _marquee_step(self):
        if not self.marquees_drawn:  # the last full paint had nothing to scroll
            self.marquee_timer.stop()
            return
        for r in self.marquee_rects.values():
            self.update(r)

    def draw_hints(self, p, hints, right, y, fh, px):
        """Button hints from the right edge: a round (or pill-shaped) button, then its label,
        drawn for what was used last: gamepad buttons, keys, or mouse actions. code: the button
        a click presses, a function to call, or "hold" (the button fills up while held).
        Returns the left edge of what was drawn."""
        x = right
        d = int(px * 1.5)
        glyphs = HINT_GLYPHS[self.input]
        fm = p.fontMetrics()
        faces = FACE_BUTTONS[self.cfg["pad_layout"]]
        for btn, color, label, code in hints:
            if self.input == "pad" and btn in faces:  # named and coloured as on this kind of pad
                btn, color = faces[btn][0], QColor(faces[btn][1])
            btn = glyphs.get(btn, btn)
            if btn is False:  # nothing for it on this input
                continue
            if self.input in ("keys", "mouse"):
                color = QColor("#3a3f4b")  # keycaps; mouse buttons look the same, uncoloured
            click = None
            if callable(code):
                click = code
            elif code is not None and code != "hold":
                click = lambda code=code: self.button(code)
            if btn is None:  # the mouse clicks the action itself: one button with the label in it
                bw = fm.horizontalAdvance(label) + px * 1.4
                pill = QRectF(x - bw, y + (fh - d) / 2, bw, d)
                if click:
                    self.add_hit(pill, click)
                p.setPen(Qt.NoPen)
                p.setBrush(color)
                p.drawRoundedRect(pill, d / 2, d / 2)
                p.setPen(QColor("white"))
                p.drawText(pill, Qt.AlignCenter, label)
                x -= bw + px * 1.6
                continue
            tw = fm.horizontalAdvance(label)
            bw = d if btn in SHAPES else max(d, fm.horizontalAdvance(btn) + px * 0.9)
            if click:
                self.add_hit(QRectF(x - tw - bw - 8, y, tw + bw + 8, fh), click)
            x -= tw
            p.setPen(FG)
            p.drawText(QRectF(x, y, tw, fh), Qt.AlignVCenter, label)
            x -= bw + 8
            pill = QRectF(x, y + (fh - d) / 2, bw, d)
            progress = self.hold_progress() if code == "hold" else 0
            p.setPen(Qt.NoPen)
            p.setBrush(color.darker(180) if progress else color)
            p.drawRoundedRect(pill, d / 2, d / 2)
            if progress:  # dims, then fills back up from the left while held
                p.save()
                shape = QPainterPath()
                shape.addRoundedRect(pill, d / 2, d / 2)
                p.setClipPath(shape)
                p.fillRect(QRectF(pill.left(), pill.top(), pill.width() * progress, pill.height()), color)
                p.restore()
            if btn in SHAPES:
                draw_shape(p, btn, pill.center(), d * 0.42)
            else:
                p.setPen(QColor("white"))
                p.drawText(pill, Qt.AlignCenter, btn)
            x -= px * 1.6
        return x + px * 1.6

    def draw_footer(self, p):
        lay = self.lay
        y, fh = self.height() - lay.footer, lay.footer
        px = self.hint_font()
        p.setFont(font(px))
        red, green, blue, yellow, grey = (QColor("#e5534b"), QColor("#57ab5a"), QColor("#4c8dd6"),
                                          QColor("#d4a72c"), QColor("#6b7080"))
        back = ("B", red, "Back", BTN_B)
        page = self.settings_page
        if self.choice or (self.settings_open and page == "pick"):
            hints = [back, ("A", green, "Choose", BTN_A)]
        elif self.settings_open and page == "games" and self.games_grab:
            hints = [("X", blue, "Drop", BTN_X), ("UD", grey, "Move", None)]
        elif self.settings_open and page == "games":
            hints = [back, ("X", blue, "Move", BTN_X), ("A", green, "Show / hide", BTN_A)]
        elif self.settings_open and page == "game":
            hints = [back, ("LR", grey, "Poster / thumbnail", None), ("A", green, "Change image", BTN_A)]
        elif self.settings_open:
            items = self.settings_items()
            opens = items[min(self.set_sel, len(items) - 1)][0] in ("Game", "Games")
            hints = [back, ("LR", grey, "Change", None), ("A", green, "Open" if opens else "All values", BTN_A)]
        else:
            close = ("B", red, "Close", lambda: self.close_menu("Close clicked")) if self.input == "mouse" \
                else ("B", red, "Hold to close", "hold")
            hints = [close, ("START", grey, "Settings", BTN_START),
                     ("Y", yellow, "Fullscreen" if self.cfg["windowed"] else "Window", BTN_Y)]
            if self.games:
                hints += [("X", blue, "View", BTN_X)] + ([("LBRB", grey, "Move", None)] if self.custom_order() else []) \
                    + [("A", green, "Play", BTN_A)]
        left = self.draw_hints(p, hints, self.width() - lay.margin, y, fh, px)
        self.draw_info(p, QRectF(lay.margin, y, left - 2 * lay.margin, fh))

    def draw_info(self, p, rect):
        """Bottom left: the selected game (title, launcher, place in the list), or where in the
        settings we are."""
        fh = self.lay.footer
        big = font(max(16, int(fh * 0.34)), bold=True)
        small = font(max(14, int(fh * 0.25)))  # about 24 px on a 1080p screen
        if self.settings_open:
            g = self.by_key.get(self.game_key)
            name = self.title(g) if g else ""
            trail = {"main": ["Settings"], "games": ["Settings", "Games"], "game": ["Settings", name],
                     "pick": ["Settings", name, KIND_NAMES[self.pick_kind]]}[self.settings_page]
            p.setFont(big)
            p.setPen(FG)
            p.drawText(rect, Qt.AlignVCenter, p.fontMetrics().elidedText("  ›  ".join(trail), Qt.ElideRight,
                                                                          int(rect.width())))
            return
        if not self.games:
            return
        # the title sits on the same baseline as the button hints on the right, the meta line above it
        g = self.games[self.sel]
        fm = p.fontMetrics()  # still the hints' font
        base = rect.top() + (rect.height() - fm.height()) / 2 + fm.ascent()
        meta = f"{SOURCE_NAMES.get(g.source, g.source)}  ·  {self.sel + 1} / {len(self.games)}"
        if self.fetcher.running:
            meta += "  ·  Fetching art…"
        p.setFont(big)
        p.setPen(FG)
        bfm = p.fontMetrics()
        self.draw_marquee(p, QRectF(rect.left(), base - bfm.ascent(), rect.width(), bfm.height()), g.title, "footer")
        cap = p.fontMetrics().capHeight()
        p.setFont(small)
        p.setPen(DIM)
        p.drawText(QPointF(rect.left(), base - cap - small.pixelSize() * 0.6),
                   p.fontMetrics().elidedText(meta, Qt.ElideRight, int(rect.width())))

    def draw_empty(self, p):
        """No game to show: say why, and what to do."""
        if self.all_games:
            n = len(self.all_games)
            head = f"All {n} games are hidden" if n > 1 else "The only game is hidden"
            body = "Settings  ›  Games shows them again."
        else:
            head = "No games found"
            body = ("Looked for .desktop games (Game category), Bottles programs and Heroic games. "
                    "Install a game with one of them, then open the menu again.")
        self.draw_message(p, head, body, FG)

    def draw_message(self, p, head, body, head_color, top=None, note=""):
        """A heading and a paragraph, centred above the footer (or from y=top), and an optional
        smaller note under them."""
        px = self.font_px(self.height() * 0.026, 16, 30)
        w = min(self.width() - 2 * self.lay.margin, px * 34)
        flags = Qt.TextWordWrap | Qt.AlignHCenter
        head_f, body_f = font(px * 1.5, bold=True), font(px)

        def height(f, text):
            p.setFont(f)
            return p.fontMetrics().boundingRect(QRectF(0, 0, w, 10000).toRect(), flags, text).height()
        head_h, body_h = height(head_f, head), height(body_f, body)
        y = top if top is not None else (self.height() - self.lay.footer - head_h - px * 0.8 - body_h) / 2
        x = (self.width() - w) / 2
        p.setFont(head_f)
        p.setPen(head_color)
        p.drawText(QRectF(x, y, w, head_h), flags, head)
        p.setFont(body_f)
        p.setPen(DIM)
        p.drawText(QRectF(x, y + head_h + px * 0.8, w, body_h), flags, body)
        if note:
            p.setFont(font(px * 0.8))
            p.setPen(QColor(DIM.red(), DIM.green(), DIM.blue(), 190))
            p.drawText(QRectF(x, y + head_h + px * 1.6 + body_h, w, px * 3), flags, note)

    def draw_launch(self, p):
        """The game's poster while it starts, or why it did not."""
        st = self.launching
        g = st["game"]
        p.fillRect(self.rect(), QColor(0, 0, 0, 60))
        ph = self.height() * 0.42
        rect = QRectF((self.width() - ph * 2 / 3) / 2, self.height() * 0.13, ph * 2 / 3, ph)
        self.draw_image(p, rect, self.pixmap_for(g, rect.width(), rect.height()), 12)
        top = rect.bottom() + self.height() * 0.05
        if not st["error"]:
            self.draw_message(p, g.title, "Starting…", FG, top)
            return
        code = st["error"]
        name = self.title(g)
        head, body = {
            "126": (f"{name} can't be run",
                    "Its program is there but won't run, often after a broken update or a lost permission. "
                    "Repair it in its own launcher, or hide it here."),
            "127": (f"{name} isn't installed any more",
                    "Its launcher or program is gone. Reinstall it, or hide it from the menu."),
        }.get(code, (f"{name} quit right away",
                     "It closed as soon as it started. Try again, or open it in its own launcher to see why."))
        self.draw_message(p, head, body, ERROR, top,
                          note=f"Exit status {code}. On the desktop, couchpick --list shows its command.")
        fh = self.lay.footer
        p.setFont(font(self.hint_font()))
        grey = QColor("#6b7080")
        hints = [("B", grey, "Back", BTN_B), ("X", grey, "Hide this game", BTN_X)]
        if self.launch_retryable():
            hints.append(("A", grey, "Try again", BTN_A))
        self.draw_hints(p, hints, self.width() - self.lay.margin, self.height() - fh, fh, self.hint_font())

    def draw_settings(self, p):
        overlay = QRectF(0, 0, self.width(), self.height() - self.lay.footer)
        self.add_hit(overlay, lambda: self.button(BTN_B))  # a click beside the panel goes back
        if self.settings_page == "games":
            self.draw_games_page(p)
        elif self.settings_page == "game":
            self.draw_game_page(p)
        elif self.settings_page == "pick":
            self.draw_pick_page(p)
        else:
            items = self.settings_items()
            self.set_sel = min(self.set_sel, len(items) - 1)
            self.draw_list_panel(p, "Settings", items, self.set_sel, self.settings_row, self.sections,
                                 note=f"Couchpick {__version__}")
            if self.choice:
                self.draw_choice(p, self.selected_row)

    def settings_row(self, i, step=None):
        """Mouse on row i of the settings: hover selects it (step None), a click opens its values."""
        self.select("set_sel", i)
        if step is not None:
            self.settings_change(step)
        self.update()

    def game_row(self, i, step=None):
        """Mouse on image i of a game's page: hover selects it, a click opens the picker."""
        self.select("game_sel", i)
        if step is not None:
            self.game_change(0)
        self.update()

    def draw_list_panel(self, p, title, items, sel, on_row, sections=None, note=""):
        """A panel with a title and label / value rows, grouped under headings
        (sections: row index -> heading); it scrolls when the rows do not all fit.
        on_row(i, step): the mouse on a row (step None: hover; 0: click; -1/+1: the arrows).
        note: small print at the right of the title."""
        sections = sections or {}
        px = self.font_px(self.height() * 0.024, 15, 26)
        row_h = px * 2.1
        sec_h = px * 2.1  # a heading: more room above it than below
        w = min(self.width() - 2 * self.lay.margin, px * 40)
        pad = px * 1.2
        head_h = row_h * 1.3
        ys, y = [], 0.0
        for i in range(len(items)):
            if i in sections:
                y += sec_h
            ys.append(y)
            y += row_h
        content_h = y + px * 0.6
        view_h = min(content_h, self.height() - self.lay.footer - self.lay.margin - head_h)
        h = head_h + view_h
        panel = QRectF((self.width() - w) / 2, (self.height() - self.lay.footer - h) / 2, w, h)
        # keep the selected row, and the heading right above it, in view
        need_top = ys[sel] - (sec_h if sel in sections else 0)
        if need_top < self.list_top:
            self.list_top = need_top
        elif ys[sel] + row_h > self.list_top + view_h:
            self.list_top = ys[sel] + row_h - view_h
        self.list_top = max(0.0, min(self.list_top, content_h - view_h))
        self.draw_panel(p, panel)
        p.setFont(font(px * 1.15, bold=True))
        p.setPen(FG)
        p.drawText(QRectF(panel.left() + pad, panel.top(), w - 2 * pad, head_h), Qt.AlignVCenter, title)
        if note:
            p.setFont(font(px * 0.8))
            p.setPen(DIM)
            p.drawText(QRectF(panel.left() + pad, panel.top(), w - 2 * pad, head_h), Qt.AlignRight | Qt.AlignVCenter,
                       note)
        area = QRectF(panel.left(), panel.top() + head_h, w, view_h)
        hf = font(px * 0.8, bold=True)
        f = font(px, bold=True)
        p.save()
        p.setClipRect(area)
        for i, (label, value, _) in enumerate(items):
            top = area.top() + ys[i] - self.list_top
            if i in sections and top - sec_h >= area.top() - 1 and top <= area.bottom():
                p.setFont(hf)
                p.setPen(ACCENT)
                p.drawText(QRectF(panel.left() + pad, top - sec_h, w - 2 * pad, sec_h - px * 0.25),
                           Qt.AlignLeft | Qt.AlignBottom, sections[i])
            if top + row_h < area.top() or top > area.bottom():
                continue
            row = QRectF(panel.left() + pad * 0.5, top, w - pad, row_h)
            selected = i == sel
            if selected:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(91, 157, 255, 45))
                p.drawRoundedRect(row, 10, 10)
            f.setBold(selected)
            p.setFont(f)
            p.setPen(FG if selected else DIM)
            p.drawText(row.adjusted(pad * 0.5, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, label)
            # the value gets whatever the label leaves; long names lose their end, not the arrows
            avail = row.width() - pad * 2 - p.fontMetrics().horizontalAdvance(label) - px * 2
            fm = p.fontMetrics()
            right = row.right() - pad * 0.5
            if selected:  # a long value scrolls between the arrows
                opening, closing = "‹  ", "  ›"
                vw = max(0, min(fm.horizontalAdvance(value), avail - fm.horizontalAdvance(opening + closing)))
                v_right = right - fm.horizontalAdvance(closing)
                p.drawText(QRectF(v_right, row.top(), right - v_right, row_h), Qt.AlignRight | Qt.AlignVCenter,
                           closing)
                self.draw_marquee(p, QRectF(v_right - vw, row.top(), vw, row_h), value, "setting")
                p.drawText(QRectF(row.left(), row.top(), v_right - vw - row.left(), row_h),
                           Qt.AlignRight | Qt.AlignVCenter, opening)
                text_w = fm.horizontalAdvance(opening + closing) + vw
            else:
                text = fm.elidedText(value, Qt.ElideRight, int(avail))
                p.drawText(row.adjusted(0, 0, -pad * 0.5, 0), Qt.AlignRight | Qt.AlignVCenter, text)
            self.add_hit(row.intersected(area), lambda i=i: on_row(i, 0), lambda i=i: on_row(i))
            if selected:
                self.selected_row = row
                # the ‹ › around the value step it back / forward
                aw = px * 1.6
                left = right - text_w
                self.add_hit(QRectF(left - aw / 3, row.top(), aw, row_h).intersected(area), lambda i=i: on_row(i, -1))
                self.add_hit(QRectF(right - aw * 2 / 3, row.top(), aw, row_h).intersected(area),
                             lambda i=i: on_row(i, 1))
        p.restore()
        p.setFont(f)
        p.setPen(DIM)
        if self.list_top > 0:
            p.drawText(QRectF(panel.left(), area.top() - px, w, px), Qt.AlignCenter, "▲")
        if self.list_top + view_h < content_h - px:  # the bottom padding is not a row
            p.drawText(QRectF(panel.left(), panel.bottom() - px, w, px), Qt.AlignCenter, "▼")
        return panel

    def draw_image(self, p, rect, pm, radius=6, empty="", px=14):
        """An ("art"/"icon", pixmap) from pixmap_for / image_pixmap, clipped to a rounded rect."""
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        p.setClipPath(clip, Qt.IntersectClip)
        p.fillRect(rect, QColor("#2a2e38"))
        if pm:
            draw_art(p, rect, pm)
        elif empty:
            p.setFont(font(px))
            p.setPen(DIM)
            p.drawText(rect, Qt.AlignCenter | Qt.TextWordWrap, empty)
        p.restore()

    def draw_game_page(self, p):
        """One game's poster and thumbnail side by side; A on one opens its picker."""
        g = self.by_key[self.game_key]
        items = self.game_items()
        px = self.font_px(self.height() * 0.024, 15, 26)
        pad = px * 1.2
        w = min(self.width() - 2 * self.lay.margin, px * 40)
        inner = w - 2 * pad
        p.setFont(font(px * 1.15, bold=True))
        title_lines = wrap_lines(p.fontMetrics(), g.title, inner)
        head_h = px * 3 + p.fontMetrics().height() * (len(title_lines) - 1)
        cap_h = px * 3.4  # the image's name and where it comes from, under it
        avail = self.height() - self.lay.footer - 2 * self.lay.margin
        ph = max(40, min((inner - pad) / (2 / 3 + 16 / 9), avail - head_h - cap_h - pad))
        total = ph * 2 / 3 + pad + ph * 16 / 9
        h = head_h + ph + cap_h + pad * 0.5
        panel = QRectF((self.width() - w) / 2, (self.height() - self.lay.footer - h) / 2, w, h)
        self.draw_panel(p, panel)
        p.setPen(FG)
        p.drawText(QRectF(panel.left() + pad, panel.top(), inner, head_h), Qt.AlignVCenter, "\n".join(title_lines))
        x0 = panel.left() + (w - total) / 2
        top = panel.top() + head_h
        rects = [QRectF(x0, top, ph * 2 / 3, ph), QRectF(x0 + ph * 2 / 3 + pad, top, ph * 16 / 9, ph)]
        for i, (rect, (label, value, _)) in enumerate(zip(rects, items)):
            selected = i == self.game_sel
            pm = self.pixmap_for(g, rect.width(), rect.height())
            self.draw_image(p, rect, pm, 8, "No image", px)
            if selected:
                self.draw_focus(p, rect, 8, pm)
            self.add_hit(rect.adjusted(0, 0, 0, cap_h), lambda i=i: self.game_row(i, 0), lambda i=i: self.game_row(i))
            p.setFont(font(px, bold=selected))
            p.setPen(FG if selected else DIM)
            p.drawText(QRectF(rect.left(), rect.bottom() + px * 0.6, rect.width(), px * 1.4), Qt.AlignCenter, label)
            p.setFont(font(px * 0.85))
            p.setPen(DIM)
            p.drawText(QRectF(rect.left(), rect.bottom() + px * 2, rect.width(), px * 1.2), Qt.AlignCenter, value)

    def draw_pick_page(self, p):
        """Grid of every image found for the game, "Automatic" first."""
        g = self.by_key[self.game_key]
        kind = self.pick_kind
        aspect = 2 / 3 if kind == "tall" else 16 / 9
        px = self.font_px(self.height() * 0.022, 15, 24)
        pad = px * 1.2
        gap = px * 0.8
        w = self.width() - 2 * self.lay.margin
        h = self.height() - self.lay.footer - 2 * self.lay.margin
        panel = QRectF(self.lay.margin, self.lay.margin, w, h)
        self.draw_panel(p, panel)
        head_h = px * 3
        p.setFont(font(px * 1.15, bold=True))
        p.setPen(FG)
        head = QRectF(panel.left() + pad, panel.top(), w - 2 * pad, head_h)
        title = f"{KIND_NAMES[kind]}: {self.title(g)}"
        p.drawText(head, Qt.AlignVCenter, p.fontMetrics().elidedText(title, Qt.ElideRight, int(w * 0.6)))
        f = font(px)
        p.setFont(f)
        p.setPen(DIM)
        n = len(self.pick_refs) - 1
        info = f"{n} image" + ("" if n == 1 else "s")
        if self.pick_busy:
            info = f"Searching…  {info}"
        p.drawText(head, Qt.AlignRight | Qt.AlignVCenter, info)
        # grid: about 2 rows of posters or 3 rows of thumbnails
        area = QRectF(panel.left() + pad, panel.top() + head_h, w - 2 * pad, h - head_h - pad)
        rows_wanted = 2.2 if kind == "tall" else 3.2
        target_w = max(60, (area.height() / rows_wanted - gap) * aspect)
        cols = max(2, round((area.width() + gap) / (target_w + gap)))
        tw = (area.width() - gap * (cols - 1)) / cols
        th = tw / aspect
        if th > area.height():
            th = area.height()
            tw = th * aspect
        self.pick_cols = cols
        stride = th + gap
        visible = max(1, int((area.height() + gap) // stride))
        row = self.pick_sel // cols
        if row < self.pick_top:
            self.pick_top = row
        elif row >= self.pick_top + visible:
            self.pick_top = row - visible + 1
        chosen = (self.cfg["art_pick"].get(g.key) or {}).get(kind)
        p.save()
        p.setClipRect(area.adjusted(-10, -10, 10, 10))
        for i, r in enumerate(self.pick_refs):
            rr, cc = divmod(i, cols)
            if rr < self.pick_top or rr >= self.pick_top + visible + 1:
                continue
            rect = QRectF(area.left() + cc * (tw + gap), area.top() + (rr - self.pick_top) * stride, tw, th)
            path = getattr(g, f"art_{kind}") if r is None else self.pick_paths[r]
            key = (path, int(tw), int(th))
            if key not in self.pick_cache:
                self.pick_cache[key] = self.image_pixmap(path, tw, th)
            self.draw_image(p, rect, self.pick_cache[key], 8, "Automatic\n(no image)" if r is None else "", px)
            self.add_hit(rect.intersected(area), lambda i=i: self.pick_click(i), lambda i=i: self.pick_hover(i))
            size = self.image_size(path) if path else None
            if r is None:
                band = QRectF(rect.left(), rect.bottom() - px * 2, rect.width(), px * 2)
                p.fillRect(band, QColor(0, 0, 0, 165))
                p.setPen(FG)
                p.drawText(band, Qt.AlignCenter, "Automatic")
            elif size and size.isValid():
                p.setFont(font(px * 0.75))
                label = f"{size.width()} × {size.height()}"
                lw = p.fontMetrics().horizontalAdvance(label) + px
                pill = QRectF(rect.right() - lw - 6, rect.bottom() - px * 1.5 - 6, lw, px * 1.5)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 170))
                p.drawRoundedRect(pill, px * 0.75, px * 0.75)
                p.setPen(FG)
                p.drawText(pill, Qt.AlignCenter, label)
                p.setFont(f)
            if r == chosen:
                d = px * 1.6
                mark = QRectF(rect.right() - d - 6, rect.top() + 6, d, d)
                p.setPen(Qt.NoPen)
                p.setBrush(ACCENT)
                p.drawEllipse(mark)
                p.setPen(QColor("white"))
                p.drawText(mark, Qt.AlignCenter, "✓")
            if i == self.pick_sel:
                self.draw_ring(p, rect, 8)
        p.restore()
        p.setPen(DIM)
        if self.pick_top > 0:
            p.drawText(QRectF(area.left(), area.top() - px * 1.1, area.width(), px), Qt.AlignCenter, "▲")
        if (len(self.pick_refs) - 1) // cols >= self.pick_top + visible:
            p.drawText(QRectF(area.left(), area.bottom() + pad * 0.1, area.width(), px), Qt.AlignCenter, "▼")


    def games_row(self, i, click=False):
        if i != self.games_sel:
            self.games_sel = i
            if not click:
                self.play_tick()
        if click:
            self.toggle_hidden(self.all_games[i])
        self.update()

    def draw_games_page(self, p):
        """Every game with a thumbnail and an on/off switch: on = shown in the menu."""
        games = self.all_games
        hidden = set(self.cfg["hidden"])
        px = self.font_px(self.height() * 0.022, 15, 24)
        row_h = px * 3.2
        avail_h = self.height() - self.lay.footer - 2 * self.lay.margin
        head_h = row_h * 1.1
        rows = max(1, min(len(games), int((avail_h - head_h - px) // row_h)))
        self.games_rows_visible = rows
        if self.games_sel < self.games_top:
            self.games_top = self.games_sel
        elif self.games_sel >= self.games_top + rows:
            self.games_top = self.games_sel - rows + 1
        self.games_top = max(0, min(self.games_top, len(games) - rows))
        w = min(self.width() - 2 * self.lay.margin, px * 40)
        h = head_h + rows * row_h + px
        panel = QRectF((self.width() - w) / 2, (self.height() - self.lay.footer - h) / 2, w, h)
        self.draw_panel(p, panel)
        pad = px * 1.2
        p.setFont(font(px * 1.15, bold=True))
        p.setPen(FG)
        head = QRectF(panel.left() + pad, panel.top(), w - 2 * pad, head_h)
        p.drawText(head, Qt.AlignVCenter, "Games")
        f = font(px)
        p.setFont(f)
        p.setPen(DIM)
        n_hidden = len(hidden & set(self.by_key))
        p.drawText(head, Qt.AlignRight | Qt.AlignVCenter, f"{len(games) - n_hidden} shown, {n_hidden} hidden"
                   f"   ·   {SORT_NAMES[self.cfg['sort']]}")
        y = panel.top() + head_h
        self.games_rows, self.games_grips = [], []
        moving = self.games_grab or self.drag_game is not None
        for i in range(self.games_top, self.games_top + rows):
            g = games[i]
            shown = g.key not in hidden
            selected = i == self.games_sel
            row = QRectF(panel.left() + pad * 0.5, y, w - pad, row_h)
            if selected:
                p.setPen(QPen(ACCENT, 2) if moving else Qt.NoPen)
                p.setBrush(QColor(91, 157, 255, 70 if moving else 45))
                p.drawRoundedRect(row, 10, 10)
            self.add_hit(row, lambda i=i: self.games_row(i, True), None if moving else lambda i=i: self.games_row(i))
            # grip: drag it to reorder
            grip = QRectF(row.left(), row.top(), px * 1.8, row_h)
            if self.custom_order():
                p.setPen(FG if selected else DIM)
                p.drawText(grip, Qt.AlignCenter, "⠿")
                self.add_hit(grip)
                self.games_rows.append((row, i))
                self.games_grips.append((grip, i))
            th = row_h * 0.76
            thumb = QRectF(grip.right(), row.top() + (row_h - th) / 2, th * 16 / 9, th)
            p.save()
            if not shown:
                p.setOpacity(0.35)
            self.draw_image(p, thumb, self.pixmap_for(g, thumb.width(), thumb.height()))
            p.restore()
            # on/off switch
            sw_h = px * 1.3
            sw = QRectF(row.right() - pad * 0.5 - sw_h * 1.9, row.center().y() - sw_h / 2, sw_h * 1.9, sw_h)
            p.setPen(Qt.NoPen)
            p.setBrush(ACCENT if shown else QColor("#3a3f4b"))
            p.drawRoundedRect(sw, sw_h / 2, sw_h / 2)
            knob = sw_h - 6
            kx = sw.right() - 3 - knob if shown else sw.left() + 3
            p.setBrush(QColor("white"))
            p.drawEllipse(QRectF(kx, sw.top() + 3, knob, knob))
            # title, on two lines when it is long
            tx = thumb.right() + pad * 0.8
            text_rect = QRectF(tx, row.top(), sw.left() - pad * 0.8 - tx, row_h)
            f.setBold(selected)
            p.setFont(f)
            p.setPen(FG if shown else DIM)
            fm = p.fontMetrics()
            lines = wrap_lines(fm, self.title(g), text_rect.width(), elide=not selected)
            ly = text_rect.center().y() - fm.height() * len(lines) / 2
            for n, line in enumerate(lines):
                self.draw_marquee(p, QRectF(text_rect.left(), ly, text_rect.width(), fm.height()), line, ("games", n))
                ly += fm.height()
            y += row_h
        # scroll hints
        p.setPen(DIM)
        if self.games_top > 0:
            p.drawText(QRectF(panel.left(), panel.top() + head_h - px, w, px), Qt.AlignCenter, "▲")
        if self.games_top + rows < len(games):
            p.drawText(QRectF(panel.left(), panel.bottom() - px, w, px), Qt.AlignCenter, "▼")


def quit_on_signals(app):
    """Ctrl+C / SIGTERM: Qt's loop never hands control back to Python, so signals are
    written to a socket that the loop watches instead (no polling timer)."""
    rsock, wsock = socket.socketpair()
    rsock.setblocking(False)
    wsock.setblocking(False)
    signal.set_wakeup_fd(wsock.fileno())
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: None)  # the Python handler only needs to exist

    def wake():
        try:
            rsock.recv(64)
        except BlockingIOError:
            return
        print("couchpick: closing, signal received", flush=True)
        app.quit()

    notifier = QSocketNotifier(rsock.fileno(), QSocketNotifier.Read, app)
    notifier.activated.connect(wake)
    app._signal_sockets = (rsock, wsock, notifier)  # keep them alive


def run(games, js_path, cfg, primary_name):
    app = QApplication.instance() or QApplication(sys.argv)
    quit_on_signals(app)
    app.setApplicationName("couchpick")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(QIcon.fromTheme(APP_ID, QIcon.fromTheme("input-gaming")))
    menu = Menu(app, games, js_path, cfg)
    name = cfg["screen"] or primary_name
    screen = next((s for s in app.screens() if s.name() == name), app.primaryScreen())
    menu.target_screen = screen
    menu.setScreen(screen)
    menu.setWindowFlag(Qt.WindowStaysOnTopHint)
    menu.apply_mode()
    menu.raise_()
    menu.activateWindow()
    return app.exec()
