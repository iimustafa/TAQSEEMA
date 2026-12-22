"""Draw a poster as a PNG with Pillow.

Everything on the poster (titles, dates, prices, the QR code) is drawn here from PosterData, in Taqseema's own
colors and fonts. This is a template design, not AI art: the only optional AI part is a background picture
(backgrounds.py), and text is never left to an image model.

Pillow on this setup has no complex-text engine (raqm), so Arabic is shaped with arabic-reshaper (joined letter
forms) and put in visual order with python-bidi before drawing. Lines are wrapped *before* that step, on logical
text, so a wrapped line still reads right-to-left.
"""
import io
import random
from functools import lru_cache
from pathlib import Path

import arabic_reshaper
import segno
from bidi import get_display
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path(__file__).resolve().parent / "fonts"

SIZES = {
    "post": (1080, 1350, "بوست ٤:٥ (1080×1350)"),
    "story": (1080, 1920, "ستوري (1080×1920)"),
    "square": (1080, 1080, "مربع (1080×1080)"),
}
LAYOUTS = {"spotlight": "إضاءة", "pitch": "الملعب", "ticket": "تذكرة"}

# The site's palette (static/css/site.css :root). No new colors.
BG, PANEL, PANEL_2, PANEL_3 = "#07060B", "#111018", "#191723", "#221F2F"
VIO, VIO_2, MINT, MINT_INK, RED, GOLD = "#7B3CFF", "#A47BFF", "#19F2B4", "#06110D", "#FF2E55", "#FFC94D"
WHITE, MUTE = "#F4F2FA", "#9A96AD"
# Accent pairs a "regenerate" cycles through: (main accent, second accent).
ACCENTS = [(MINT, VIO), (VIO_2, MINT), (GOLD, VIO), (MINT, VIO_2)]


@lru_cache(maxsize=64)
def font(kind, size):
    files = {"regular": "IBMPlexSansArabic-Regular.ttf", "semibold": "IBMPlexSansArabic-SemiBold.ttf",
             "bold": "IBMPlexSansArabic-Bold.ttf", "digits": "Oswald[wght].ttf"}
    loaded = ImageFont.truetype(str(FONTS / files[kind]), max(int(size), 8))
    if kind == "digits":
        try:
            loaded.set_variation_by_name("Bold")
        except (OSError, ValueError):
            pass
    return loaded


def ar(text):
    """Logical Arabic text -> joined letters in visual order, ready for ImageDraw."""
    return get_display(arabic_reshaper.reshape(str(text)))


def width(text, face):
    return face.getlength(ar(text))


def wrap(text, face, max_width, max_lines):
    """Split on words into lines that fit; the last line gets "…" if the text is cut."""
    words, lines, line = str(text).split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if width(trial, face) <= max_width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and width(last + "…", face) > max_width:
            last = last[:-1]
        lines[-1] = last.rstrip() + "…"
    return lines


def _rgba(hex_color, alpha=255):
    hex_color = hex_color.lstrip("#")
    return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4)) + (alpha,)


def _glow(canvas, center, radius, color, alpha):
    """A soft radial light, drawn small and scaled up (much faster than blurring the full canvas)."""
    w, h = canvas.size
    k = 8
    layer = Image.new("RGBA", (w // k, h // k), (0, 0, 0, 0))
    cx, cy, r = center[0] // k, center[1] // k, radius // k
    ImageDraw.Draw(layer).ellipse((cx - r, cy - r, cx + r, cy + r), fill=_rgba(color, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(r * 0.6)).resize((w, h), Image.BILINEAR)
    canvas.alpha_composite(layer)


def _cover(picture, size):
    """Scale and crop a background picture to fill ``size``."""
    w, h = size
    scale = max(w / picture.width, h / picture.height)
    picture = picture.convert("RGBA").resize((int(picture.width * scale) + 1, int(picture.height * scale) + 1))
    left, top = (picture.width - w) // 2, (picture.height - h) // 2
    return picture.crop((left, top, left + w, top + h))


class Poster:
    def __init__(self, data, size="post", layout="spotlight", variant=0, background=None):
        self.data, self.layout, self.variant = data, layout, variant
        self.W, self.H, _ = SIZES[size]
        self.size = size
        self.accent, self.accent_2 = ACCENTS[variant % len(ACCENTS)]
        if data.cancelled:
            self.accent = RED
        self.rand = random.Random(variant)
        self.m = 84  # outer margin
        self.img = Image.new("RGBA", (self.W, self.H), _rgba(BG))
        self.background = background

    # ---- drawing primitives ----
    @property
    def d(self):
        return ImageDraw.Draw(self.img)

    def text(self, x_right, y, text, face, fill):
        """Right-aligned (RTL) single line; ``y`` is the top of the line box."""
        self.d.text((x_right, y), ar(text), font=face, fill=fill, anchor="ra")

    def chip(self, x_right, y, text, face, fill, ink, pad=(26, 12)):
        w = width(text, face)
        h = face.size * 1.45
        box = (x_right - w - pad[0] * 2, y, x_right, y + h + pad[1] * 2 - 12)
        self.d.rounded_rectangle(box, radius=int((box[3] - box[1]) / 2), fill=fill)
        self.d.text((x_right - pad[0], (box[1] + box[3]) / 2), ar(text), font=face, fill=ink, anchor="rm")
        return box

    # ---- backgrounds ----
    def paint_background(self):
        W, H = self.W, self.H
        if self.background is not None:
            self.img.alpha_composite(_cover(self.background, (W, H)))
            shade = Image.new("RGBA", (W, H), _rgba(BG, 175))
            self.img.alpha_composite(shade)
        r = self.rand
        _glow(self.img, (int(W * r.uniform(.7, 1.0)), int(H * r.uniform(-.05, .15))), int(W * .7), self.accent_2, 120)
        _glow(self.img, (int(W * r.uniform(0, .3)), int(H * r.uniform(.8, 1.05))), int(W * .6), self.accent, 70)
        if self.layout == "pitch":
            self.pitch_lines()

    def pitch_lines(self):
        layer = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        g = ImageDraw.Draw(layer)
        line = _rgba(self.accent_2, 70)
        inset = 40
        g.rounded_rectangle((inset, inset, self.W - inset, self.H - inset), radius=36, outline=line, width=4)
        mid = self.H // 2
        g.line((inset, mid, self.W - inset, mid), fill=line, width=4)
        r = int(self.W * .17)
        g.ellipse((self.W / 2 - r, mid - r, self.W / 2 + r, mid + r), outline=line, width=4)
        box_w, box_h = int(self.W * .46), int(self.H * .1)
        g.rectangle(((self.W - box_w) / 2, inset, (self.W + box_w) / 2, inset + box_h), outline=line, width=4)
        g.rectangle(((self.W - box_w) / 2, self.H - inset - box_h, (self.W + box_w) / 2, self.H - inset), outline=line, width=4)
        self.img.alpha_composite(layer)

    # ---- blocks: each returns (height, draw(y)) at scale s ----
    def header(self, s):
        brand, latin = font("bold", 46 * s), font("digits", 26 * s)
        badge = font("semibold", 30 * s)
        h = max(brand.size * 1.5, badge.size * 1.45 + 12)

        def draw(y):
            right = self.W - self.m
            self.text(right, y, "تقسيمة", brand, WHITE)
            bw = width("تقسيمة", brand)
            self.d.text((right - bw - 14 * s, y + brand.size * .42), "TAQSEEMA", font=latin, fill=self.accent, anchor="ra")
            fill = RED if self.data.cancelled else self.accent
            ink = WHITE if self.data.cancelled else MINT_INK
            text = self.data.badge
            x_right = self.m + width(text, badge) + 52
            self.chip(x_right, y, text, badge, fill, ink)
        return h, draw

    def title(self, s):
        face = font("bold", (104 if self.size != "square" else 88) * s)
        lines = wrap(self.data.title, face, self.W - 2 * self.m, 3 if self.size == "story" else 2)
        step = face.size * 1.28

        def draw(y):
            for i, line in enumerate(lines):
                self.text(self.W - self.m, y + i * step, line, face, WHITE)
        return step * len(lines), draw

    def date(self, s):
        big = font("digits", 190 * s)
        small, time_face = font("semibold", 40 * s), font("regular", 36 * s)
        h = big.size * 1.12

        def draw(y):
            right = self.W - self.m
            box = self.d.textbbox((right, y), self.data.date_big, font=big, anchor="ra")
            self.d.text((right, y - (box[1] - y)), self.data.date_big, font=big, fill=self.accent, anchor="ra")
            x = box[0] - 34 * s
            self.d.line((x + 14 * s, y + 18 * s, x + 14 * s, y + h - 18 * s), fill=_rgba(WHITE, 60), width=3)
            mid = y + h / 2
            if self.data.time:
                self.text(x - 14 * s, mid - small.size * 1.3, self.data.date_small, small, WHITE)
                self.text(x - 14 * s, mid + small.size * 0.05, self.data.time, time_face, MUTE)
            else:
                self.text(x - 14 * s, mid - small.size * 0.7, self.data.date_small, small, WHITE)
        return h, draw

    def facts(self, s, rows):
        label, value = font("regular", 30 * s), font("semibold", 38 * s)
        step = value.size * 1.6
        pad = 34 * s
        boxed = self.layout in ("pitch", "ticket")
        label_w = max((width(k, label) for k, _ in rows), default=0) + 14 * s + 16 * s + 34 * s  # dot + gap + label + gap
        h = step * len(rows) + (2 * pad if boxed else 0)

        def draw(y):
            right, left = self.W - self.m, self.m
            if boxed and self.layout == "pitch":
                panel = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
                ImageDraw.Draw(panel).rounded_rectangle((left, y, right, y + h), radius=int(28 * s), fill=_rgba(PANEL, 215))
                self.img.alpha_composite(panel)
            inner = right - (pad if boxed else 0)
            top = y + (pad if boxed else 0)
            for i, (k, v) in enumerate(rows):
                row_y = top + i * step
                dot = 7 * s
                cy = row_y + value.size * .72
                self.d.ellipse((inner - dot * 2, cy - dot, inner, cy + dot), fill=self.accent)
                self.text(inner - dot * 2 - 16 * s, row_y + (value.size - label.size) * .55, k, label, MUTE)
                lines = wrap(v, value, inner - label_w - left - (pad if boxed else 0) - 20 * s, 1)
                self.text(inner - label_w - 20 * s, row_y, lines[0], value, WHITE)
        return h, draw

    def stat(self, s):
        big, caption = font("digits", 92 * s), font("semibold", 34 * s)
        bar_h = 18 * s
        h = big.size * 1.1 + bar_h + 24 * s
        number, label, fill = self.data.stat

        def draw(y):
            right, left = self.W - self.m, self.m
            box = self.d.textbbox((right, y), number, font=big, anchor="ra")
            self.d.text((right, y - (box[1] - y)), number, font=big, fill=WHITE, anchor="ra")
            self.text(box[0] - 22 * s, y + (box[3] - box[1]) - caption.size * 1.35, label, caption, MUTE)
            bar_y = y + big.size * 1.1
            self.d.rounded_rectangle((left, bar_y, right, bar_y + bar_h), radius=int(bar_h / 2), fill=PANEL_3)
            done = max(min(fill, 1), 0)
            if done:  # fills from the right, the start of an RTL line
                self.d.rounded_rectangle((right - (right - left) * done, bar_y, right, bar_y + bar_h),
                                         radius=int(bar_h / 2), fill=self.accent)
        return h, draw

    def footer(self, s):
        price_face, hint = font("bold", 54 * s), font("regular", 28 * s)
        qr_size = int(210 * s)
        h = max(qr_size, price_face.size * 2.6)
        action = self.data.action

        def draw(y):
            right, left = self.W - self.m, self.m
            if self.layout == "ticket":
                self.d.line((left, y - 40 * s, right, y - 40 * s), fill=_rgba(MUTE, 120), width=3)
            self.text(right, y + 4 * s, "الرسوم", hint, MUTE)
            self.text(right, y + hint.size * 1.5, self.data.price, price_face, self.accent if not self.data.cancelled else MUTE)
            self.text(right, y + hint.size * 1.5 + price_face.size * 1.45, action, hint, MUTE)
            if self.data.url:
                self.qr(left, y + (h - qr_size) / 2, qr_size)
        return h, draw

    def qr(self, x, y, size):
        code = segno.make(self.data.url, error="m")
        matrix = list(code.matrix)
        n = len(matrix)
        quiet = 2
        cell = size / (n + quiet * 2)
        self.d.rounded_rectangle((x, y, x + size, y + size), radius=int(size * .08), fill="#FFFFFF")
        for row, line in enumerate(matrix):
            for col, on in enumerate(line):
                if on:
                    cx, cy = x + (col + quiet) * cell, y + (row + quiet) * cell
                    self.d.rectangle((cx, cy, cx + cell + .6, cy + cell + .6), fill=BG)

    # ---- composition ----
    def compose(self):
        self.paint_background()
        rows = list(self.data.facts)
        if self.size == "square":
            rows = rows[:3]
        elif self.size == "post":
            rows = rows[:5]
        top, bottom = self.m, self.H - self.m
        for s in (1.0, .94, .88, .82, .76, .7, .64):
            parts = self._parts(s, rows)
            need = sum(h for h, _ in parts) + self._min_gap(s) * (len(parts) - 1)
            if need <= bottom - top or s == .64:
                break
        while need > bottom - top and len(rows) > 1:  # still too tall at the smallest scale: drop the last facts
            rows = rows[:-1]
            parts = self._parts(s, rows)
            need = sum(h for h, _ in parts) + self._min_gap(s) * (len(parts) - 1)

        if self.layout == "ticket":
            self.ticket_card(parts, s)
        # Spread the spare height over the gaps, but not so much the poster looks empty in the middle.
        gaps = len(parts) - 1
        spare = max(bottom - top - need, 0)
        extra = min(spare / gaps, 120 * s) if gaps else 0
        y = top
        heights = [h for h, _ in parts]
        offset = (spare - extra * gaps) / 2 if gaps else 0
        for i, (h, draw) in enumerate(parts):
            if i == len(parts) - 1:  # the footer always sits at the bottom
                y = bottom - h
            elif i == 1:
                y += offset
            draw(y)
            y += heights[i] + self._min_gap(s) + extra
        return self.img.convert("RGB")

    def _min_gap(self, s):
        return 44 * s if self.size != "story" else 60 * s

    def _parts(self, s, rows):
        parts = [self.header(s), self.title(s), self.date(s)]
        if rows:
            parts.append(self.facts(s, rows))
        if self.data.stat[0]:
            parts.append(self.stat(s))
        parts.append(self.footer(s))
        return parts

    def ticket_card(self, parts, s):
        """The ticket layout: a panel card with notches where the stub (price and QR) tears off."""
        inset = 40
        card = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        g = ImageDraw.Draw(card)
        g.rounded_rectangle((inset, inset, self.W - inset, self.H - inset), radius=44, fill=_rgba(PANEL, 230),
                            outline=_rgba(self.accent_2, 110), width=3)
        stub_y = self.H - self.m - parts[-1][0] - 40 * s
        r = 34
        for cx in (inset, self.W - inset):
            g.ellipse((cx - r, stub_y - r, cx + r, stub_y + r), fill=(0, 0, 0, 0))
        self.img.alpha_composite(card)
        holes = ImageDraw.Draw(self.img)
        for cx in (inset, self.W - inset):
            holes.ellipse((cx - r, stub_y - r, cx + r, stub_y + r), fill=BG)


def render(data, size="post", layout="spotlight", variant=0, background=None):
    """PosterData -> PNG bytes."""
    if size not in SIZES or layout not in LAYOUTS:
        raise ValueError("Unknown poster size or layout")
    image = Poster(data, size, layout, variant, background).compose()
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()
