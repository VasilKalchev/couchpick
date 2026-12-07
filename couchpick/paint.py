"""Drawing helpers that need no menu state: colours, glows, backdrops, button symbols, tile layout."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene

BG = QColor("#0e1014")
FG = QColor("#e8eaf0")
DIM = QColor("#8a90a0")
ACCENT = QColor("#5b9dff")
ERROR = QColor("#ff8a80")


def font(px, bold=False):
    f = QFont("sans")
    f.setPixelSize(int(px))
    f.setBold(bold)
    return f


def _render_blurred(painter, pixmap, radius, rect, offset=0):
    """Paint `rect` of a Gaussian-blurred pixmap (placed at -offset, -offset) with `painter`."""
    item = QGraphicsPixmapItem(pixmap)
    item.setOffset(-offset, -offset)
    effect = QGraphicsBlurEffect()
    effect.setBlurRadius(radius)
    effect.setBlurHints(QGraphicsBlurEffect.QualityHint)
    item.setGraphicsEffect(effect)
    scene = QGraphicsScene()
    scene.addItem(item)
    scene.render(painter, rect, rect)


_glow_cache = {}


def focus_glow(w, h, radius, spread, color=ACCENT):
    """A glow for a w x h rounded item: a tight bright halo inside a wide soft one, both
    Gaussian-blurred so they fade out smoothly instead of in steps. Cached per size and colour."""
    key = (w, h, radius, spread, color.rgb())
    if key in _glow_cache:
        return _glow_cache[key]
    m = int(spread * 3)  # room for the blur tails
    img = QImage(w + 2 * m, h + 2 * m, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    for blur, grow in ((spread * 2.2, spread * 0.5), (spread * 0.6, 3)):
        layer = QImage(img.size(), QImage.Format_ARGB32_Premultiplied)
        layer.fill(Qt.transparent)
        lp = QPainter(layer)
        lp.setRenderHint(QPainter.Antialiasing)
        lp.setPen(Qt.NoPen)
        lp.setBrush(color)
        lp.drawRoundedRect(QRectF(m - grow, m - grow, w + 2 * grow, h + 2 * grow), radius + grow, radius + grow)
        lp.end()
        _render_blurred(painter, QPixmap.fromImage(layer), blur, QRectF(layer.rect()))
    painter.end()
    if len(_glow_cache) > 32:
        _glow_cache.clear()
    _glow_cache[key] = img
    return img


def glow_color(pixmap):
    """The colour a picture gives off: its strongest hue (vivid pixels count more than dull
    ones), made light enough to glow. Art without colour glows white."""
    img = pixmap.toImage().scaled(24, 24, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    bins = [[0.0, 0.0] for _ in range(24)]  # per 15 degrees of hue: weight, weighted saturation
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            h, sat, val = c.hsvHueF(), c.hsvSaturationF(), c.valueF()
            if h < 0 or c.alphaF() < 0.5:
                continue
            weight = sat * sat * val
            b = bins[int(h * 24) % 24]
            b[0] += weight
            b[1] += weight * sat
    best = max(range(24), key=lambda i: bins[i][0] + 0.5 * (bins[i - 1][0] + bins[(i + 1) % 24][0]))
    weight, sat = bins[best]
    if weight < 4:  # a few faint specks of colour: grey art
        return QColor(235, 238, 245)
    hues = [(i, bins[i % 24][0]) for i in (best - 1, best, best + 1)]  # red sits at both ends
    hue = sum((i + 0.5) * w for i, w in hues) / sum(w for _, w in hues) / 24 % 1.0
    return QColor.fromHsvF(hue, min(0.85, max(0.45, sat / weight)), 1.0)


BLUR_LEVELS = [0, 1, 2, 3, 4, 5, 6, 8, 10]  # blur radius, in pixels of a 320 px wide copy


def blurred(path, w, h, level):
    """The image scaled to cover w x h and blurred, for the backdrop."""
    src = QPixmap(path) if path else QPixmap()
    if src.isNull():
        return None
    # blur a smaller copy (cheap), with a margin so the soft edges fall outside the result;
    # the copy is bigger for a light blur, so it does not just look low-res
    sw = int(min(w, 320 * max(1, 6 / max(level, 1))))
    sh = max(1, int(sw * h / w))
    radius = level * sw / 320
    m = int(radius * 2) + 2
    # the picture covers exactly sw x sh, whatever the level (no zoom); the margin around it
    # repeats its edge pixels, so the blur has something to spread into
    cover = src.scaled(sw, sh, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    cover = cover.copy((cover.width() - sw) // 2, (cover.height() - sh) // 2, sw, sh)
    small = QPixmap(sw + 2 * m, sh + 2 * m)
    painter = QPainter(small)
    painter.drawPixmap(m, m, cover)
    # per axis: (where in `small`, how long, from where in `cover`, how long) for margin, edge pixel
    xs = ((0, m, 0, 1), (m + sw, m, sw - 1, 1), (m, sw, 0, sw))
    ys = ((0, m, 0, 1), (m + sh, m, sh - 1, 1), (m, sh, 0, sh))
    for tx, tw, sx, sxw in xs:
        for ty, th, sy, syh in ys:
            if (tw, th) != (sw, sh):  # the middle is the picture itself
                painter.drawPixmap(QRectF(tx, ty, tw, th), cover, QRectF(sx, sy, sxw, syh))
    painter.end()
    img = QImage(sw, sh, QImage.Format_ARGB32_Premultiplied)
    img.fill(BG)
    painter = QPainter(img)
    _render_blurred(painter, small, radius, QRectF(0, 0, sw, sh), m)
    painter.end()
    out = QPixmap.fromImage(img).scaled(int(w), int(h), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    painter = QPainter(out)
    painter.fillRect(out.rect(), QColor(BG.red(), BG.green(), BG.blue(), 175))
    painter.end()
    return out


def draw_art(p, rect, pm, icon_cy=None):
    """An ("art", pixmap) from Menu.pixmap_for, centred and cropped to rect, or an ("icon", pixmap)
    at its own size, centred (vertically on icon_cy when given)."""
    kind, pix = pm
    if kind == "art":
        p.drawPixmap(rect, pix, QRectF((pix.width() - rect.width()) / 2, (pix.height() - rect.height()) / 2,
                                       rect.width(), rect.height()))
        return
    dpr = pix.devicePixelRatio()
    iw, ih = pix.width() / dpr, pix.height() / dpr
    cy = rect.center().y() if icon_cy is None else icon_cy
    p.drawPixmap(QRectF(rect.center().x() - iw / 2, cy - ih / 2, iw, ih), pix, QRectF(pix.rect()))


def draw_shape(p, shape, center, size):
    """A PlayStation face button symbol, in white, about size px across."""
    p.save()
    p.setPen(QPen(QColor("white"), max(1.5, size * 0.16), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    r = size / 2
    x, y = center.x(), center.y()
    if shape == "cross":
        p.drawLine(QPointF(x - r, y - r), QPointF(x + r, y + r))
        p.drawLine(QPointF(x - r, y + r), QPointF(x + r, y - r))
    elif shape == "circle":
        p.drawEllipse(center, r, r)
    elif shape == "square":
        p.drawRect(QRectF(x - r * 0.9, y - r * 0.9, r * 1.8, r * 1.8))
    else:
        p.drawPolygon([QPointF(x, y - r), QPointF(x + r * 1.05, y + r * 0.75), QPointF(x - r * 1.05, y + r * 0.75)])
    p.restore()


def gradient(w, h):
    """The backdrop without game art: deep blue to violet, with two soft glows."""
    out = QPixmap(int(w), int(h))
    p = QPainter(out)
    base = QLinearGradient(0, 0, w, h)
    base.setColorAt(0, QColor("#101a33"))
    base.setColorAt(0.55, QColor("#0d0f1a"))
    base.setColorAt(1, QColor("#1d0f2e"))
    p.fillRect(out.rect(), base)
    for cx, cy, r, color in ((0.12, 0.05, 0.75, QColor(70, 130, 255, 70)),
                             (0.92, 0.95, 0.7, QColor(190, 70, 255, 60)),
                             (0.6, 0.35, 0.45, QColor(40, 200, 200, 22))):
        glow = QRadialGradient(cx * w, cy * h, r * max(w, h))
        glow.setColorAt(0, color)
        glow.setColorAt(1, QColor(color.red(), color.green(), color.blue(), 0))
        p.fillRect(out.rect(), glow)
    p.end()
    return out


def wrap_lines(fm, text, width, max_lines=2, elide=True):
    """Word-wrap into at most max_lines, the last one taking the rest (elided, unless elide is
    False: for text that scrolls)."""
    lines, cur = [], ""
    for word in text.split():
        test = f"{cur} {word}".strip()
        if not cur or fm.horizontalAdvance(test) <= width:
            cur = test
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines - 1] + [" ".join(lines[max_lines - 1:])]
    return [fm.elidedText(line, Qt.ElideRight, int(width)) if elide else line for line in lines]


class Layout:
    """Tile geometry for the current view and window size."""

    def __init__(self, view, w, h, scale=1.0):
        short = min(w, h)
        self.margin = max(24, int(short * 0.045))
        self.gap = max(12, int(short * 0.022))
        self.top = self.margin
        # two lines: the selected game's title, then its launcher and place in the list
        self.footer = max(72, int(h * 0.09 * scale))
        self.view_h = max(1, h - self.top - self.footer)
        avail = w - 2 * self.margin
        g = self.gap
        aspect, rows = (2 / 3, 2.2) if view == "posters" else (16 / 9, 3.4)
        # pick the column count that gives about `rows` visible rows, then fill the width.
        # Sized from the medium view and grown with the Size setting: larger means larger
        # tiles (fewer per row), not tiles squeezed by the taller footer.
        base_h = max(1, h - self.top - max(72, int(h * 0.09)))
        target_w = max(80, (base_h / rows - g) * aspect * scale)
        cols = max(1, round((avail + g) / (target_w + g)))
        while True:
            tw = (avail - g * (cols - 1)) / cols
            th = tw / aspect
            # at least two whole rows on screen: a cut second row hides half the choices
            if 2 * th + g <= self.view_h or cols >= 30:
                break
            cols += 1
        self.cols, self.tile_w, self.tile_h = cols, tw, th
        self.stride = th + g

    def visible_rows(self):
        return max(1, int((self.view_h + self.gap) // self.stride))

    def rect(self, i, scroll):
        r, c = divmod(i, self.cols)
        return QRectF(self.margin + c * (self.tile_w + self.gap), self.top + r * self.stride - scroll,
                      self.tile_w, self.tile_h)
