#!/usr/bin/python3
"""Builds the demo games' posters (data/demo-art/) from open-source games' own art and logos.

Downloads the source images from each game's repository (cached in ~/.cache/couchpick/demo-art-src),
crops them to a tall poster (2:3) and a wide thumbnail (16:9), darkens the bottom and puts the
game's logo on it. Needs Pillow. Run from the repository: make demo-art
Who made what, and under which license: data/demo-art/CREDITS.md
"""

import os
import sys
import urllib.request
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter

Image.MAX_IMAGE_PIXELS = None  # some menu art is big

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/demo-art"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "couchpick/demo-art-src"
GH = "https://raw.githubusercontent.com/"
SIZES = {"tall": (600, 900), "wide": (1280, 720)}

ZAD = "0ad/0ad/HEAD/binaries/data/mods/public/art/textures/ui/"
SPD = "00-Evan/shattered-pixel-dungeon/HEAD/core/src/main/assets/"
UNV = "Unvanquished/Unvanquished/HEAD/pkg/unvanquished_src.dpkdir/ui/assets/"

# slug: art (one file, layers to stack, or {"tall": .., "wide": ..}), logo (likewise), and options:
#   focus: (x, y) to crop around, as fractions of the art, for tall and wide
#   logo_w: logo width as a fraction of the poster's, tall and wide
#   pixel: scale the logo without smoothing; right: the wide poster's logo goes right
#   cutout: (top, bottom, glow) the art is a figure on transparency: put it on a gradient
GAMES = {
    "0-a-d": dict(art=[ZAD + f"pregame/backgrounds/seleucid1_{i}.png" for i in (1, 2, 3)],
                  logo=ZAD + "pregame/shell/logo/product.dds", focus=((0.72, 0.5), (0.6, 0.45)), logo_w=(0.8, 0.36)),
    "battle-for-wesnoth": dict(art="wesnoth/wesnoth/master/data/campaigns/Heir_To_The_Throne/images/story/httt_story1.webp",
                               logo="wesnoth/wesnoth/master/images/misc/logo.png",
                               focus=((0.33, 0.4), (0.5, 0.35)), logo_w=(0.9, 0.42)),
    "veloren": dict(art="veloren/veloren/HEAD/assets/voxygen/background/bg_12.jpg",
                    logo="veloren/veloren/HEAD/assets/voxygen/element/v_logo.png",
                    focus=((0.55, 0.5), (0.5, 0.5)), logo_w=(0.8, 0.36), pixel=True),
    "shattered-pixel-dungeon": dict(art=SPD + "splashes/mage.jpg",
                                    logo={"tall": (SPD + "interfaces/banners.png", (0, 0, 140, 95)),
                                          "wide": (SPD + "interfaces/banners.png", (0, 98, 240, 158))},
                                    focus=((0.5, 0.5), (0.5, 0.45)), logo_w=(0.75, 0.4), pixel=True),
    "supertuxkart": dict(art="supertuxkart/stk-code/HEAD/data/skins/cartoon/background.jpg",
                         logo="supertuxkart/stk-code/HEAD/data/gui/icons/logo.png",
                         focus=((0.6, 0.5), (0.5, 0.5)), logo_w=(0.6, 0.26)),
    "xonotic": dict(art="xonotic/xonotic-data.pk3dir/master/gfx/menu/luminos/background.tga",
                    logo=("xonotic/xonotic/master/misc/logos/xonotic_logo.png", "black-is-clear"),
                    focus=((0.55, 0.45), (0.5, 0.4)), logo_w=(0.85, 0.4)),
    "flare": dict(art="flareteam/flare-game/HEAD/mods/fantasycore/images/menus/backgrounds/dungeon.jpg",
                  logo="flareteam/flare-game/HEAD/mods/empyrean_campaign/images/menus/logo.png",
                  focus=((0.5, 0.45), (0.5, 0.45)), logo_w=(0.85, 0.4)),
    "hedgewars": dict(art="hedgewars/hw/HEAD/frontend-qt6/res/Background.png",
                      logo="hedgewars/hw/HEAD/frontend-qt6/res/HedgewarsTitle.png",
                      focus=((0.5, 0.5), (0.5, 0.5)), logo_w=(0.62, 0.3)),
    "freedoom": dict(art="freedoom/freedoom/HEAD/manual/cover/minigunner.png",
                     logo="freedoom/freedoom/HEAD/graphics/titlepic/freedm_title.png",
                     focus=((0.45, 0.4), (0.5, 0.35)), logo_w=(0.85, 0.4)),
    "naev": dict(art="naev/naev-artwork/HEAD/2D/intro/faster_than_light.png",
                 logo=("text", "NAEV"),  # the game draws its title as text: so does this
                 focus=((0.62, 0.45), (0.5, 0.45)), logo_w=(0.6, 0.28)),
    "unknown-horizons": dict(art="unknown-horizons/unknown-horizons/HEAD/content/gui/images/background/mainmenu/bg_1.png",
                             logo="unknown-horizons/unknown-horizons/HEAD/content/gui/images/logos/uh.svg",
                             focus=((0.58, 0.45), (0.5, 0.45)), logo_w=(0.55, 0.24)),
    "megaglest": dict(art="MegaGlest/megaglest-data/HEAD/scenarios/lobby_access/loading_screen.jpg",
                      logo="MegaGlest/megaglest-data/HEAD/docs/glest_factions/images/logo.png",
                      focus=((0.47, 0.55), (0.5, 0.5)), logo_w=(0.85, 0.42), right=True),
    "unvanquished": dict(art={"tall": UNV + "background/human.png", "wide": UNV + "background/duel.png"},
                         logo=UNV + "logos/fuzzy_blue.png", cutout=("#12303f", "#02060a", (120, 200, 240, 140)),
                         focus=((0.3, 0.42), (0.5, 0.42)), logo_w=(0.6, 0.26), right=True),
}


def fetch(path):
    local = CACHE / path.replace("/", "_")
    if path.endswith(".svg"):  # rendered by Qt, which can, into a PNG next to it
        png = local.with_suffix(".png")
        if not png.exists():
            fetch_bytes(path, local)
            from PySide6.QtGui import QGuiApplication, QImage, QPainter
            from PySide6.QtCore import Qt
            from PySide6.QtSvg import QSvgRenderer
            app = QGuiApplication.instance() or QGuiApplication(["demo_art", "-platform", "offscreen"])  # noqa: F841
            r = QSvgRenderer(str(local))
            size = r.defaultSize().scaled(1600, 1600, Qt.KeepAspectRatio)
            img = QImage(size, QImage.Format_ARGB32_Premultiplied)
            img.fill(0)
            q = QPainter(img)
            r.render(q)
            q.end()
            img.save(str(png))
        return Image.open(png)
    fetch_bytes(path, local)
    return Image.open(local)


def fetch_bytes(path, local):
    if not local.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        print("download", GH + path, file=sys.stderr)
        with urllib.request.urlopen(GH + path, timeout=60) as r:
            local.write_bytes(r.read())


def load_art(spec, kind, cutout):
    if isinstance(spec, dict):
        spec = spec[kind]
    if isinstance(spec, list):  # 0 A.D.'s menu art comes as parallax layers: stack them
        im = fetch(spec[0]).convert("RGBA")
        for layer in spec[1:]:
            im.alpha_composite(fetch(layer).convert("RGBA").resize(im.size))
        return im
    im = fetch(spec).convert("RGBA")
    if cutout:
        im = on_gradient(im, *cutout)
    return im


def load_logo(spec, kind):
    if isinstance(spec, dict):
        spec = spec[kind]
    path, how = spec if isinstance(spec, tuple) else (spec, None)
    if path == "text":
        return text_logo(how)
    im = fetch(path).convert("RGBA")
    if isinstance(how, tuple):  # a part of a sprite sheet
        im = im.crop(how)
    elif how == "black-is-clear":  # drawn on black, no transparency
        im.putalpha(im.convert("L").point(lambda v: min(255, int(v * 3))))
        im = ImageEnhance.Brightness(im).enhance(1.8)
    return im.crop(im.getchannel("A").point(lambda v: 255 if v > 20 else 0).getbbox())


def text_logo(text):
    """Spaced-out capitals with a cold glow, for a game without a logo picture."""
    import subprocess
    from PIL import ImageDraw, ImageFont
    font = ImageFont.truetype(subprocess.run(["fc-match", "-f", "%{file}", "sans:bold"], capture_output=True,
                                             text=True).stdout, 200)
    spaced = "\u2009".join(text)
    l, t, r, b = font.getbbox(spaced)
    pad = 60
    im = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
    glow = im.copy()
    ImageDraw.Draw(glow).text((pad - l, pad - t), spaced, font=font, fill=(90, 170, 255, 255))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(24)))
    ImageDraw.Draw(im).text((pad - l, pad - t), spaced, font=font, fill=(235, 245, 255, 255))
    return im


def on_gradient(fig, top, bottom, glow):
    w, h = fig.size
    pad = int(h * 0.12)
    mask = Image.linear_gradient("L").resize((w, h + pad))
    bg = Image.composite(Image.new("RGBA", (w, h + pad), bottom), Image.new("RGBA", (w, h + pad), top), mask)
    g = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    g.alpha_composite(Image.new("RGBA", (w // 2, h // 2), glow), (w // 4, h // 6))
    bg.alpha_composite(g.filter(ImageFilter.GaussianBlur(w // 6)))
    bg.alpha_composite(ImageEnhance.Contrast(ImageEnhance.Brightness(fig).enhance(2.1)).enhance(1.1), (0, pad))
    return bg


def cover(im, size, fx, fy):
    W, H = size
    s = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x = min(max(0, round(im.width * fx - W / 2)), im.width - W)
    y = min(max(0, round(im.height * fy - H / 2)), im.height - H)
    return im.crop((x, y, x + W, y + H))


def fade(im, start, strength):
    W, H = im.size
    mask = Image.new("L", (W, H), 0)
    mask.paste(Image.linear_gradient("L").resize((W, H - int(H * start))).point(lambda v: int(v * strength)),
               (0, int(H * start)))
    return Image.composite(Image.new("RGBA", (W, H), (8, 8, 12, 255)), im, mask)


def place(im, logo, width, cx, cy, pixel):
    w = round(width)
    h = round(logo.height * w / logo.width)
    logo = logo.resize((w, h), Image.NEAREST if pixel else Image.LANCZOS)
    x, y = round(cx - w / 2), round(min(cy - h / 2, im.height * 0.96 - h))  # keep a bottom margin
    shadow = Image.new("RGBA", im.size, (0, 0, 0, 0))
    shadow.paste(Image.new("RGBA", logo.size, (0, 0, 0, 255)), (x, y + max(2, h // 30)),
                 logo.getchannel("A").point(lambda v: int(v * 0.8)))
    im.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(max(3, h // 15))))
    im.alpha_composite(logo, (x, y))


def poster(g, kind):
    W, H = SIZES[kind]
    tall = kind == "tall"
    im = cover(load_art(g["art"], kind, g.get("cutout")), (W, H), *g["focus"][0 if tall else 1])
    im = fade(im, 0.55, 0.85) if tall else fade(im, 0.45, 0.8)
    lw = W * g["logo_w"][0 if tall else 1]
    if tall:
        cx, cy = W / 2, H * 0.86
    else:
        cx, cy = W * 0.08 + lw / 2, H * 0.8
        if g.get("right"):
            cx = W - cx
    place(im, load_logo(g["logo"], kind), lw, cx, cy, g.get("pixel", False))
    return im.convert("RGB")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for slug, g in GAMES.items():
        for kind in SIZES:
            path = OUT / f"{slug}-{kind}.jpg"
            poster(g, kind).save(path, quality=85, optimize=True)
            print(path)
