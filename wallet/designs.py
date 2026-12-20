"""The looks a player can pick for their passport.

Every design is built from Taqseema's own identity (the hero's diagonal slashes, the logo's ring, the violet band with
its moving stripes, the pitch markings, the night and sand palettes) and is drawn as a calm interactive background by
static/js/passport-scenes.js. The design shows on the passport page, on the pass, and on the full-page passport the
QR code opens; the QR code takes the design's colours (always dark modules on a light plate, so phones read it).
"""
import segno

DEFAULT = "signature"

# key: (label, QR modules, QR plate, browser bar colour)
DESIGNS = {
    "signature": ("تقسيمة", "#07060b", "#ffffff", "#07060b"),
    "ring": ("الشعار", "#2a1366", "#ffffff", "#07060b"),
    "stripes": ("البنفسجي", "#2a0f80", "#ffffff", "#7b3cff"),
    "field": ("الملعب", "#050c09", "#effff8", "#050c09"),
    "mint": ("النعناعي", "#06110d", "#e9fff7", "#07060b"),
    "sand": ("الرملي", "#3b1a08", "#fffaf2", "#f6f0e6"),
}
CHOICES = [(key, value[0]) for key, value in DESIGNS.items()]


def resolve(choice):
    """The design to draw for a saved choice (unknown or old values fall back to the default)."""
    return choice if choice in DESIGNS else DEFAULT


def qr(url, design, border=2):
    """The passport's QR code in the design's colours, as an SVG data URI."""
    _, dark, light, _ = DESIGNS[resolve(design)]
    return segno.make(url, error="h").svg_data_uri(dark=dark, light=light, border=border)


def bar_colour(design):
    return DESIGNS[resolve(design)][3]
