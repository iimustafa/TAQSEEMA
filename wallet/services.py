"""The player's passport card: the section on their passport page, the link their phone opens, and the
home-screen card. The card is drawn from live data on every visit, so it's always current.
"""
import hmac

import segno
from django.conf import settings
from django.core import signing
from django.urls import reverse

from . import data, designs
from .models import WalletPass, new_token


def panel(user):
    """Everything the "My Digital Player Passport" section shows. Creates the membership number on first view."""
    if not data.eligible(user):
        return None
    record = data.membership(user)
    content = data.content(user, record)
    design = designs.resolve(record.design)
    return {
        "card": content,
        "record": record,
        "design": design,
        "designs": designs.CHOICES,
        "qr": designs.qr(card_url(record), design),  # opens the card, drawn in the card's colours
        "phone_qr": segno.make(phone_link(user), error="m").svg_data_uri(dark="#ffffff", light=None, border=0),
        "phone_minutes": PHONE_LINK_MINUTES,
        "card_url": card_url(record),
    }


# ---- opening the card on the phone by scanning a code on the computer ----

PHONE_LINK_SALT = "wallet.phone-add"
PHONE_LINK_MINUTES = 15


def phone_link(user):
    """A short-lived signed link the player's phone can open to get *their own* card, without logging in on
    the phone. It carries the membership number only (never the db id) and expires after PHONE_LINK_MINUTES."""
    record = data.membership(user)
    token = signing.dumps({"s": record.serial}, salt=PHONE_LINK_SALT)
    return data.absolute(reverse("wallet:add", args=[token]))


def user_from_phone_link(token):
    """The player a phone link belongs to, or None if it's invalid, expired, or the card was replaced."""
    try:
        payload = signing.loads(token, salt=PHONE_LINK_SALT, max_age=PHONE_LINK_MINUTES * 60)
    except signing.BadSignature:  # includes SignatureExpired
        return None
    record = WalletPass.objects.select_related("user__profile").filter(serial=str(payload.get("s", ""))).first()
    if record is None or not data.eligible(record.user):
        return None
    return record.user


def device_kind(request):
    agent = request.headers.get("User-Agent", "")
    if any(name in agent for name in ("iPhone", "iPad", "iPod")):
        return "ios"
    if "Android" in agent:
        return "android"
    return "other"


# ---- the home-screen card ----

def link_here(request, path):
    """The absolute link to ``path`` on the address this page was opened on. Behind a tunnel or proxy Django sees
    plain http, so when the host is the one in SITE_URL its scheme (https) is used."""
    from urllib.parse import urlsplit

    site = urlsplit(settings.SITE_URL)
    if site.netloc and site.netloc == request.get_host():
        return f"{site.scheme}://{site.netloc}{path}"
    return request.build_absolute_uri(path)


def card_url(record):
    return data.absolute(reverse("wallet:card", args=[record.serial, record.card_key]))


def record_from_card(serial, key):
    record = WalletPass.objects.select_related("user__profile").filter(serial=serial).first()
    if record is None or not data.eligible(record.user) or not hmac.compare_digest(record.card_key.encode(), str(key).encode()):
        return None
    return record


def set_design(user, choice):
    """Save the look of the player's card. Returns the design to draw (auto resolved)."""
    if choice not in dict(designs.CHOICES):
        raise ValueError(choice)
    record = data.membership(user)
    record.design = choice
    record.save(update_fields=["design"])
    return designs.resolve(choice)


def reset_card_key(user):
    """Retire every saved home-screen card link of this player."""
    record = data.membership(user)
    record.card_key = new_token()
    record.save(update_fields=["card_key"])
    return record
