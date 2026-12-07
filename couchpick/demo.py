"""Made-up games with generated art, for screenshots, tests and trying the menu out.

`couchpick --demo` shows them in a sandbox of its own (settings, play history and cache under
$COUCHPICK_DEMO_DIR, by default $XDG_RUNTIME_DIR/couchpick-demo), so the real ones are not
touched. Playing a game runs `true`. Every title and picture here is invented.
"""

import json
import math
import os
import re
import time
from pathlib import Path

# title, source, played (days ago, None: never), art style (None: no art), two colours
GAMES = [
    ("Switchback Postal", "Native", 0.1, "mountains", "#1d2b53", "#ffb35c"),
    ("Neon Drift Syndicate", "Epic", 1, "sun", "#2a0b45", "#ff4fa3"),
    ("Saltmarsh Cartographer", "Bottles", 3, "waves", "#0f3d4a", "#9fe3d0"),
    ("Marble Garden Co-op", "Native", 5, "orbs", "#0b1026", "#7cd67a"),
    ("The Last Ferry to Vesk", "Epic", 9, "moon", "#141b33", "#e8dcb5"),
    ("Tin Can Derby", "Bottles", 14, "stripes", "#3b2314", "#e0a246"),
    ("Kitefall", "Native", 20, "sun", "#0d3b66", "#f4d35e"),
    ("Night Shift Choir", "Epic", 31, "city", "#120e1f", "#c86bfa"),
    ("Tiny Tactics Tavern", "Native", None, "stripes", "#2d4a22", "#f2e8cf"),
    ("Glacier Run 2: Thaw", "Epic", None, "mountains", "#d7ecf5", "#2b6a8f"),
    ("Midnight Laundromat", "Native", None, None, "#22304a", "#6fd3ff"),
    ("Origami Office", "Bottles", None, None, "#3a2a4d", "#f7d9a8"),
    ("Pocket Siege Tactics: The Definitive Edition", "Epic", None, "orbs", "#2a0d08", "#ff7a3d"),
    ("Chronicles of the Unreasonably Long Subtitle: The Complete Collector's Anniversary Edition",
     "Epic", None, None, "#402020", "#ffb86b"),
    ("Quayside Signal", "Native", None, "waves", "#1a1440", "#ff9e7a"),
    ("Moss Golem Simulator", "Bottles", None, "city", "#16261b", "#a8e063"),
]

SIZES = {"tall": (600, 900), "wide": (1280, 720)}


def sandbox():
    """Point the XDG folders at the demo's own, before couchpick.config is imported."""
    root = Path(os.environ.get("COUCHPICK_DEMO_DIR")
                or Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "couchpick-demo")
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        os.environ[var] = str(root / var.split("_")[1].lower())
    os.environ["XDG_DATA_HOME"] = str(root / "data")  # no real .desktop games, Bottles or Heroic
    settings = root / "config/couchpick/settings.json"
    if not settings.exists():
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps({"online_art": False, "sound": "off"}))
    return root


def key(title):
    return "demo:" + re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def games(art_dir=None):
    """The demo games, their art written to art_dir (by default the sandbox cache), and their
    play history written where the menu reads it, so "Recently played" has an order."""
    from .config import RECENT_FILE, XDG_CACHE, write_json
    from .games import Game
    art_dir = Path(art_dir or XDG_CACHE / "couchpick/demo-art")
    art_dir.mkdir(parents=True, exist_ok=True)
    now, recent, out = time.time(), {}, []
    for title, source, played, style, c1, c2 in GAMES:
        g = Game(key=key(title), title=title, source=source, argv=["true"])
        icon = art_dir / f"{g.key[5:]}-icon.svg"  # what a tile without art shows, as for real games
        icon.write_text(icon_svg(title, c1, c2))
        g.icon = str(icon)
        if style:
            for kind, (w, h) in SIZES.items():
                path = art_dir / f"{g.key[5:]}-{kind}.svg"
                path.write_text(svg(title, style, c1, c2, w, h))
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


def _lines(title, per_line):
    words, lines, cur = title.upper().split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > per_line:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + [cur]


def _motif(style, c1, c2, w, h):
    """The picture behind the title: a few flat shapes in the two colours."""
    s, cx = [], w / 2
    if style == "sun":
        r, cy = min(w, h) * 0.3, h * 0.5
        s.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#accent)"/>')
        for i in range(5):  # the cuts through the lower half
            y = cy + r * (0.15 + i * 0.18)
            s.append(f'<rect x="0" y="{y}" width="{w}" height="{r * 0.03 * (i + 2)}" fill="{c1}"/>')
        s.append(f'<rect x="0" y="{cy + r * 0.9}" width="{w}" height="{h}" fill="{_mix(c1, "#000000", 0.4)}"/>')
        for i in range(-8, 9):
            s.append(f'<line x1="{cx + i * w * 0.02}" y1="{cy + r * 0.9}" x2="{cx + i * w * 0.15}" y2="{h}" '
                     f'stroke="{c2}" stroke-opacity="0.5" stroke-width="2"/>')
        for i in range(6):
            y = cy + r * 0.9 + (h - cy - r * 0.9) * (i / 6) ** 1.6
            s.append(f'<line x1="0" y1="{y}" x2="{w}" y2="{y}" stroke="{c2}" stroke-opacity="0.5" stroke-width="2"/>')
    elif style in ("mountains", "moon"):
        if style == "moon":
            s.append(f'<circle cx="{w * 0.7}" cy="{h * 0.28}" r="{min(w, h) * 0.16}" fill="{c2}"/>')
            s.append(f'<circle cx="{w * 0.66}" cy="{h * 0.25}" r="{min(w, h) * 0.15}" fill="{c1}"/>')
        else:
            s.append(f'<circle cx="{w * 0.3}" cy="{h * 0.3}" r="{min(w, h) * 0.12}" fill="{c2}" fill-opacity="0.9"/>')
        for i, (top, t) in enumerate(((0.45, 0.25), (0.55, 0.5), (0.68, 0.75))):
            col = _mix(c1, "#000000", t * 0.7) if style == "moon" else _mix(c2, c1, 0.35 + t * 0.6)
            pts = [(0, h)]
            n = 5 + i
            for k in range(n + 1):
                pts.append((w * k / n, h * (top + (0.12 if k % 2 else -0.04) * (1 + (k * 7 + i) % 3 / 3))))
            pts.append((w, h))
            s.append(f'<polygon points="{" ".join(f"{x:.0f},{y:.0f}" for x, y in pts)}" fill="{col}"/>')
        if style == "moon":  # the ferry
            y = h * 0.7
            s.append(f'<rect x="{w * 0.3}" y="{y}" width="{w * 0.22}" height="{h * 0.03}" rx="6" fill="{c2}"/>')
            s.append(f'<rect x="{w * 0.36}" y="{y - h * 0.03}" width="{w * 0.08}" height="{h * 0.03}" fill="{c2}"/>')
    elif style == "waves":
        for i in range(7):
            y, amp, period = h * (0.4 + i * 0.09), h * 0.025, w / (1.5 + i * 0.3)
            pts = [(x, y + amp * math.sin(2 * math.pi * x / period + i)) for x in range(0, w + 20, 20)]
            pts += [(w, h), (0, h)]
            s.append(f'<polygon points="{" ".join(f"{x:.0f},{y:.0f}" for x, y in pts)}" '
                     f'fill="{_mix(c1, c2, i / 7)}"/>')
    elif style == "orbs":
        for i, (x, y, r) in enumerate(((0.3, 0.35, 0.22), (0.72, 0.25, 0.12), (0.62, 0.62, 0.28), (0.2, 0.75, 0.09))):
            s.append(f'<circle cx="{w * x}" cy="{h * y}" r="{min(w, h) * r}" fill="url(#orb)" '
                     f'fill-opacity="{0.95 - i * 0.12:.2f}"/>')
    elif style == "stripes":
        for i in range(-4, 12):
            x = w * i * 0.14
            col = c2 if i % 3 == 0 else _mix(c1, c2, 0.25)
            s.append(f'<polygon points="{x:.0f},0 {x + w * 0.07:.0f},0 {x + w * 0.07 - h * 0.6:.0f},{h} '
                     f'{x - h * 0.6:.0f},{h}" fill="{col}" fill-opacity="0.85"/>')
    elif style == "city":
        k, x = 0, 0.0
        while x < w:
            bw = w * (0.06 + (k * 37 % 5) * 0.015)
            bh = h * (0.25 + (k * 53 % 7) * 0.06)
            s.append(f'<rect x="{x:.0f}" y="{h - bh:.0f}" width="{bw - 4:.0f}" height="{bh:.0f}" '
                     f'fill="{_mix(c1, "#000000", 0.3)}"/>')
            for wy in range(int(h - bh + 14), int(h - 10), 26):
                for wx in range(int(x + 8), int(x + bw - 14), 18):
                    if (wx * 7 + wy * 3 + k) % 5 < 2:
                        s.append(f'<rect x="{wx}" y="{wy}" width="7" height="10" fill="{c2}" fill-opacity="0.8"/>')
            x += bw
            k += 1
    return "\n  ".join(s)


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


def svg(title, style, c1, c2, w, h):
    """A poster (tall) or thumbnail (wide) for a made-up game."""
    tall = h > w
    size = w * (0.11 if tall else 0.065)
    lines = _lines(title, 11 if tall else 22)
    if len(lines) > 3:
        size *= 0.75
    size = min(size, w * 0.84 / (0.68 * max(map(len, lines))))  # bold capitals: about 0.68 em each
    top = h * (0.1 if style not in ("waves", "stripes") else 0.12) + size
    text = "\n  ".join(
        f'<text x="{w * 0.08:.0f}" y="{top + i * size * 1.05:.0f}" font-family="sans-serif" font-weight="bold" '
        f'font-size="{size:.0f}" fill="#ffffff" fill-opacity="0.95">{line.replace("&", "&amp;")}</text>'
        for i, line in enumerate(lines))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{_mix(c1, "#000000", 0.35)}"/>
      <stop offset="1" stop-color="{c1}"/>
    </linearGradient>
    <linearGradient id="accent" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{_mix(c2, "#ffffff", 0.3)}"/>
      <stop offset="1" stop-color="{c2}"/>
    </linearGradient>
    <radialGradient id="orb" cx="0.35" cy="0.3" r="0.8">
      <stop offset="0" stop-color="{_mix(c2, "#ffffff", 0.5)}"/>
      <stop offset="1" stop-color="{_mix(c2, c1, 0.6)}"/>
    </radialGradient>
    <linearGradient id="shade" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#000000" stop-opacity="0.55"/>
      <stop offset="0.45" stop-color="#000000" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <rect width="{w}" height="{h}" fill="url(#sky)"/>
  {_motif(style, c1, c2, w, h)}
  <rect width="{w}" height="{h}" fill="url(#shade)"/>
  {text}
</svg>
'''
