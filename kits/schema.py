"""Validation of a saved jersey design. Anything the browser sends is checked here before it is stored."""
import copy
import re

from . import catalog

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_TEXT = {"team_name": 30, "player_name": 14, "sponsor_text": 14}
# Letters (Arabic or Latin), digits, spaces and a few marks. No markup, no control characters.
SAFE_TEXT = re.compile(r"^[\w\s؀-ۿ\.\-'’]*$")
RANGES = {"density": (2, 14), "name_size": (60, 140), "number_size": (60, 140), "number_offset": (-30, 30),
          "logo_size": (50, 150), "sponsor_size": (50, 150)}


class DesignError(ValueError):
    pass


def _choice(value, options, label):
    ids = [o["id"] if isinstance(o, dict) else o[0] for o in options]
    if value not in ids:
        raise DesignError(f"قيمة غير صحيحة: {label}.")
    return value


def clean(data):
    """A complete, valid config from ``data`` (a dict). Unknown keys are dropped; missing ones take the defaults."""
    if not isinstance(data, dict):
        raise DesignError("بيانات التصميم مو صحيحة.")
    out = copy.deepcopy(catalog.DEFAULT_CONFIG)
    sport = data.get("sport", out["sport"])
    if sport == "futsal":  # designs saved before Taqseema became football-pitch only
        sport = "football"
    out["sport"] = _choice(sport, catalog.SPORTS, "الرياضة")
    out["kit_type"] = _choice(data.get("kit_type", out["kit_type"]), catalog.KIT_TYPES, "نوع الطقم")
    out["template"] = _choice(data.get("template", out["template"]), catalog.TEMPLATES, "التصميم")
    out["collar"] = _choice(data.get("collar", out["collar"]), catalog.COLLARS, "الياقة")
    out["sleeve"] = _choice(data.get("sleeve", out["sleeve"]), catalog.SLEEVES, "الأكمام")
    out["name_font"] = _choice(data.get("name_font", out["name_font"]), catalog.FONTS, "خط الاسم")
    out["number_font"] = _choice(data.get("number_font", out["number_font"]), catalog.FONTS, "خط الرقم")
    out["number_style"] = _choice(data.get("number_style", out["number_style"]), catalog.NUMBER_STYLES, "شكل الرقم")
    out["logo_spot"] = _choice(data.get("logo_spot", out["logo_spot"]), catalog.LOGO_SPOTS, "مكان الشعار")
    out["crest"] = _choice(data.get("crest", out["crest"]), catalog.CRESTS, "الشعار الجاهز")

    colors = data.get("colors", {})
    if not isinstance(colors, dict):
        raise DesignError("الألوان مو صحيحة.")
    for key in catalog.COLOR_KEYS:
        value = colors.get(key, out["colors"][key])
        if not isinstance(value, str) or not HEX.match(value):
            raise DesignError(f"لون غير صحيح: {key}.")
        out["colors"][key] = value.lower()

    for key, limit in MAX_TEXT.items():
        value = data.get(key, "")
        if not isinstance(value, str):
            raise DesignError("النص مو صحيح.")
        value = " ".join(value.split())
        if len(value) > limit:
            raise DesignError(f"النص أطول من {limit} حرف.")
        if not SAFE_TEXT.match(value):
            raise DesignError("استخدم حروف وأرقام بس في الأسماء.")
        out[key] = value

    number = data.get("number", out["number"])
    number = str(number).strip() if number is not None else ""
    if number and not (number.isdigit() and len(number) <= 2):
        raise DesignError("الرقم من ٠ إلى ٩٩.")
    out["number"] = number

    for key, (low, high) in RANGES.items():
        value = data.get(key, out[key])
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise DesignError("قيمة خارج المدى المسموح.")
        out[key] = int(value)

    for key in ("captain", "show_shorts", "show_socks"):
        value = data.get(key, out[key])
        if not isinstance(value, bool):
            raise DesignError("قيمة غير صحيحة.")
        out[key] = value
    return out


def summary(config):
    """Human-readable rows describing the design, for designers and the downloadable spec."""
    names = lambda options: {o["id"] if isinstance(o, dict) else o[0]: (o["label"] if isinstance(o, dict) else o[1]) for o in options}
    c = config
    color_labels = {"main": "اللون الأساسي", "secondary": "اللون الثانوي", "accent": "لون التفاصيل", "sleeve": "لون الأكمام",
                    "collar": "لون الياقة", "pattern": "لون النقشة", "name": "لون الاسم", "number": "لون الرقم",
                    "shorts": "لون الشورت", "socks": "لون الجوارب"}
    rows = [
        ("الرياضة", names(catalog.SPORTS).get(c["sport"], "كرة قدم")), ("نوع الطقم", names(catalog.KIT_TYPES)[c["kit_type"]]),
        ("التصميم", names(catalog.TEMPLATES)[c["template"]]), ("الياقة", names(catalog.COLLARS)[c["collar"]]),
        ("الأكمام", names(catalog.SLEEVES)[c["sleeve"]]), ("اسم الفريق", c["team_name"] or "—"),
        ("الشعار الجاهز", names(catalog.CRESTS).get(c.get("crest", "none"), "بدون")), ("نص الراعي", c.get("sponsor_text") or "—"),
        ("اسم اللاعب", c["player_name"] or "—"), ("الرقم", c["number"] or "—"), ("شارة القائد", "نعم" if c["captain"] else "لا"),
        ("خط الاسم", names(catalog.FONTS)[c["name_font"]]), ("خط الرقم", names(catalog.FONTS)[c["number_font"]]),
        ("شكل الرقم", names(catalog.NUMBER_STYLES)[c["number_style"]]), ("مكان الشعار", names(catalog.LOGO_SPOTS)[c["logo_spot"]]),
        ("الشورت", "معروض" if c["show_shorts"] else "بدون"), ("الجوارب", "معروضة" if c["show_socks"] else "بدون"),
    ]
    colors = [(color_labels[k], c["colors"][k]) for k in catalog.COLOR_KEYS]
    return rows, colors
