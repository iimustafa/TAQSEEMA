"""PNG images for the home-screen card, drawn with Pillow in Taqseema's colors and fonts.

The brand mark is the site's logo (static/img/logo-mark.svg): a slanted violet tile with a ring of six players, the
sixth in mint (the one who completes the team), around a mint ball.
The player picture is their profile photo cropped square, or their initials when there's no photo.
"""
import io
import math
from functools import lru_cache

from PIL import Image, ImageDraw, ImageOps

from posters.render import BG, MINT, PANEL, VIO, ar, font


def _png(image):
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


def _gradient(size, start, end):
    w, h = size
    a, b = Image.new("RGB", size, start), Image.new("RGB", size, end)
    mask = Image.linear_gradient("L").rotate(-45, expand=True).resize(size)
    return Image.composite(b, a, mask) if w and h else a


@lru_cache(maxsize=16)
def brand_mark(px, background=None):
    """The logo tile, px × px. Transparent around the tile unless a background is given."""
    scale = 4
    big = px * scale
    canvas = Image.new("RGBA", (big, big), background or (0, 0, 0, 0))
    u = big / 48  # the SVG is drawn on a 48 × 48 grid
    tile = Image.new("L", (big, big), 0)
    ImageDraw.Draw(tile).polygon([(10 * u, 2 * u), (46.6 * u, 2 * u), (37.6 * u, 46 * u), (1.4 * u, 46 * u)], fill=255)
    shade = Image.linear_gradient("L").resize((big, big))  # light at the top, deep at the bottom
    canvas.paste(Image.composite(Image.new("RGB", (big, big), (0x43, 0x16, 0xB0)), Image.new("RGB", (big, big), (0x8F, 0x55, 0xFF)), shade),
                 (0, 0), tile)
    d = ImageDraw.Draw(canvas)
    r, width = 11.5 * u, 4.8 * u
    box = [24 * u - r - width / 2, 24 * u - r - width / 2, 24 * u + r + width / 2, 24 * u + r + width / 2]
    for i in range(6):  # six players around the ball; the first (top) one in mint is the one who completes the team
        color = MINT if i == 0 else (255, 255, 255)
        first, last = -120 + i * 60, -90 + i * 60
        d.arc(box, first, last, fill=color, width=round(width))
        for angle in (first, last):  # round ends, like the SVG's stroke-linecap
            x, y = 24 * u + r * math.cos(math.radians(angle)), 24 * u + r * math.sin(math.radians(angle))
            d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=color)
    d.ellipse([24 * u - 3.4 * u, 24 * u - 3.4 * u, 24 * u + 3.4 * u, 24 * u + 3.4 * u], fill=MINT)
    return _png(canvas.resize((px, px), Image.LANCZOS))


def _initials(text, px):
    canvas = Image.new("RGB", (px, px), PANEL)
    d = ImageDraw.Draw(canvas)
    d.ellipse([px * .04, px * .04, px * .96, px * .96], outline=MINT, width=max(2, px // 40))
    d.text((px / 2, px * .5), ar(text or "ك"), font=font("bold", px * .38), fill="white", anchor="mm")
    return canvas


def player_picture(avatar_file, initials, px):
    """Square photo (or initials tile), px × px."""
    if avatar_file:
        try:
            with avatar_file.open("rb") as handle:
                photo = Image.open(handle)
                photo = ImageOps.exif_transpose(photo).convert("RGB")
            return _png(ImageOps.fit(photo, (px, px), Image.LANCZOS, centering=(0.5, 0.35)))
        except (OSError, ValueError):
            pass  # unreadable or missing file: fall back to initials
    return _png(_initials(initials, px))


@lru_cache(maxsize=4)
def app_icon(px):
    """Home-screen icon: the brand mark on the site's dark background (iOS rounds the corners itself)."""
    canvas = Image.new("RGB", (px, px), BG)
    mark = Image.open(io.BytesIO(brand_mark(int(px * .62))))
    canvas.paste(mark, ((px - mark.width) // 2, (px - mark.height) // 2), mark)
    return _png(canvas)
