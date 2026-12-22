"""What goes on the player's passport card.

Only information the player already shows on their public Player Passport: name, photo, position, city, and
statistics counted from real records (player.stats). Never phone numbers, emails, notes, or the database id.
Taqseema doesn't record goals or assists and has no player verification, so those are left off the card
rather than shown as zero.
"""
import hashlib
import json
from dataclasses import asdict, dataclass

from django.conf import settings
from django.urls import reverse


from .models import WalletPass


def eligible(user):
    """Players have a passport; stadium owners and scouts don't."""
    return user.is_authenticated and user.is_active and not user.is_stadium_owner and not user.is_scout


def absolute(path):
    return settings.SITE_URL.rstrip("/") + path


@dataclass
class CardContent:
    serial: str
    name: str
    initials: str
    sport: str
    position: str
    city: str
    played: int
    mvp: int
    rating: float | None
    ratings_count: int
    member_since: str  # ISO date
    passport_url: str
    photo: str  # storage name of the avatar ("" if none); part of the fingerprint so a new photo busts the cache

    @property
    def fingerprint(self):
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    @property
    def missing(self):
        """Profile gaps worth telling the player about (the card still works without them)."""
        gaps = []
        if not self.photo:
            gaps.append("صورة شخصية")
        if not self.position:
            gaps.append("المركز")
        return gaps


def membership(user):
    """The player's card record, created on first use. Calling it again returns the same card."""
    card, _ = WalletPass.objects.get_or_create(user=user)
    return card


def content(user, card=None):
    card = card or membership(user)
    profile = user.profile
    from player.journey import overview

    numbers = overview(user)["numbers"]  # the same numbers as the passport page (tournament games included)
    return CardContent(
        serial=card.serial,
        name=user.get_full_name() or user.username,
        initials=user.initials,
        sport=settings.WALLET_SPORT,
        position=profile.get_position_display() if profile.position else "",
        city=profile.city or "",
        played=numbers["played"],
        mvp=numbers["mvp"],
        rating=numbers["rating"],
        ratings_count=numbers["ratings_count"],
        member_since=user.date_joined.date().isoformat(),
        passport_url=absolute(reverse("passport", args=[user.username])),
        photo=profile.avatar.name if profile.avatar else "",
    )
