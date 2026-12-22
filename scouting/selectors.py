"""Read-only queries for scouts. Numbers are counted from real records (player.stats rules); nothing is estimated.

Taqseema doesn't record goals or assists, so they are reported as unavailable (None), never as zero.
"""
import zlib
from datetime import timedelta

from django.db.models import Avg, Count, Exists, F, IntegerField, Max, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from bookings.models import Booking
from matches.models import Match, Participant, PlayerRating
from player import stats

from . import policy

SORTS = {
    "rating": ("-rating", "اعلى تقييم"),
    "played": ("-played", "أكثر مباريات"),
    "recent": ("-last_played", "آخر نشاط"),
    "name": ("first_name", "الاسم"),
}
RECENT_DAYS = 30


def _played_subquery(now):
    ended = Participant.objects.filter(
        player=OuterRef("pk"), status=Participant.Status.JOINED, no_show=False,
        match__status=Match.Status.OPEN, match__end__lte=now,
    )
    return (
        Subquery(ended.values("player").annotate(n=Count("pk")).values("n")[:1], output_field=IntegerField()),
        Subquery(ended.values("player").annotate(last=Max("match__start")).values("last")[:1]),
    )


def discover(scout, *, q="", city="", position="", age_group="", rating_min=None, rating_max=None,
             played_min=None, active=False, has_upcoming=False, sort="rating"):
    """Visible players with their public numbers, filtered and sorted in the database."""
    now = timezone.now()
    played, last_played = _played_subquery(now)
    rating = PlayerRating.objects.filter(rated=OuterRef("pk")).values("rated")
    qs = policy.visible_players(scout).select_related("profile", "scout_privacy").annotate(
        rating=Subquery(rating.annotate(a=Avg("score")).values("a")[:1]),
        ratings_count=Coalesce(Subquery(rating.annotate(n=Count("pk")).values("n")[:1], output_field=IntegerField()), Value(0)),
        played=Coalesce(played, Value(0)),
        last_played=last_played,
    )
    if q:
        for word in q.split()[:4]:
            qs = qs.filter(Q(first_name__icontains=word) | Q(last_name__icontains=word) | Q(username__iexact=word))
    if city:
        qs = qs.filter(profile__city=city)
    if position:
        qs = qs.filter(profile__position=position)
    if age_group:
        qs = qs.filter(policy.age_range_filter(age_group))
    if rating_min is not None:
        qs = qs.filter(rating__gte=rating_min)
    if rating_max is not None:
        qs = qs.filter(rating__lte=rating_max)
    if played_min:
        qs = qs.filter(played__gte=played_min)
    if active:
        qs = qs.filter(last_played__gte=now - timedelta(days=RECENT_DAYS))
    if has_upcoming:  # only counts activities the player chose to share
        upcoming_match = Participant.objects.filter(player=OuterRef("pk"), status=Participant.Status.JOINED,
                                                    match__status=Match.Status.OPEN, match__start__gt=now)
        upcoming_session = Booking.objects.confirmed().filter(player=OuterRef("pk"), start__gt=now).filter(
            Q(match__isnull=True) | Q(match__status=Match.Status.CANCELLED))
        qs = qs.filter(
            (Q(scout_privacy__share_matches=True) & Exists(upcoming_match))
            | (Q(scout_privacy__share_sessions=True) & Exists(upcoming_session))
        )
    order = SORTS.get(sort, SORTS["rating"])[0]
    if order.lstrip("-") in ("rating", "last_played"):
        field = order.lstrip("-")
        return qs.order_by(F(field).desc(nulls_last=True), "pk")
    return qs.order_by(order, "pk")


def card(scout, player):
    """Everything a scout may see about one player, already filtered by the player's choices."""
    p = policy.privacy(player)
    profile = player.profile
    data = {
        "player": player, "profile": profile, "age": policy.age(profile.date_of_birth),
        "privacy": p, "show_stats": p.show_stats, "show_passport": p.show_passport,
        "can_contact": p.accept_contact, "can_invite": p.accept_trials,
        "goals": None, "assists": None,  # not recorded on Taqseema
    }
    if p.show_stats:
        numbers = stats.summary(player)
        data["stats"] = numbers
        data["history"] = stats.history(player, limit=8)
        data["rating_trend"] = rating_trend(player)
    data["activities"] = activities(player, p)
    return data


def rating_trend(player, months=6):
    """Average rating received per month, oldest first, from real ratings only."""
    since = timezone.now() - timedelta(days=31 * months)
    rows = {}
    for created, score in PlayerRating.objects.filter(rated=player, created_at__gte=since).values_list("created_at", "score"):
        key = timezone.localtime(created).strftime("%Y-%m")
        rows.setdefault(key, []).append(score)
    return [{"month": k, "average": round(sum(v) / len(v), 1), "count": len(v)} for k, v in sorted(rows.items())]


def activities(player, p=None, limit=8):
    """Upcoming matches and sessions the player shares with scouts. Venue only if they share it."""
    p = p or policy.privacy(player)
    now = timezone.now()
    rows = []
    if p.share_matches:
        for entry in (Participant.objects.filter(player=player, status=Participant.Status.JOINED,
                                                 match__status=Match.Status.OPEN, match__start__gt=now)
                      .select_related("match__stadium").order_by("match__start")[:limit]):
            m = entry.match
            rows.append({"kind": "match", "label": "مباراة", "start": m.start, "end": m.end, "title": m.display_title,
                         "venue": m.stadium if p.share_venue else None,
                         "url": m.get_absolute_url() if p.share_venue else ""})
    if p.share_sessions:
        for b in (Booking.objects.confirmed().filter(player=player, start__gt=now)
                  .filter(Q(match__isnull=True) | Q(match__status=Match.Status.CANCELLED))
                  .select_related("stadium").order_by("start")[:limit]):
            rows.append({"kind": "session", "label": "حصة تمرين", "start": b.start, "end": b.end,
                         "title": f"حجز ملعب {b.stadium.get_size_display()}",
                         "venue": b.stadium if p.share_venue else None, "url": ""})
    rows.sort(key=lambda r: r["start"])
    return rows[:limit]


def compare(scout, players):
    """Side-by-side numbers. A missing value stays None (shown as «غير متوفر»), never 0."""
    rows = []
    for player in players:
        allowed = policy.allowed(scout, player, "stats")
        numbers = stats.summary(player) if allowed else {}
        recent = activities(player)[:1] if allowed else []
        rows.append({
            "player": player, "position": player.profile.get_position_display() or None,
            "age": policy.age(player.profile.date_of_birth), "allowed": allowed,
            "rating": numbers.get("rating"), "ratings_count": numbers.get("ratings_count"),
            "played": numbers.get("played"), "mvp": numbers.get("mvp"), "attendance": numbers.get("attendance"),
            "titles": numbers.get("titles"), "goals": None, "assists": None,
            "next": recent[0] if recent else None,
        })
    return rows


# The head-to-head board: the compare rows shaped for the animated screen. Only real numbers; a stat the
# player hides is "hidden", one we don't record is None. A "leader" is computed here, not guessed in the page.
BOARD_STATS = [
    # key, label, decimals, suffix, counts toward the leader
    ("rating", "تقييم اللاعبين", 1, "", True),
    ("played", "المباريات", 0, "", True),
    ("mvp", "أفضل لاعب", 0, "", True),
    ("attendance", "الحضور", 0, "%", True),
    ("titles", "البطولات", 0, "", True),
    ("goals", "الأهداف", 0, "", False),
    ("assists", "الصناعة", 0, "", False),
]


# Illustration look for the head-to-head figures: picked from the username so a player always looks the same.
SKIN_TONES = [("#c99272", "#9a6a4f"), ("#b27d5a", "#835a3f"), ("#dcab88", "#ae7f60"), ("#8f6145", "#61412e")]
SHIRT_NUMBERS = {"gk": 1, "def": 4, "mid": 8, "fwd": 9}


def figure_look(player):
    seed = zlib.crc32(player.username.encode())
    skin, skin_d = SKIN_TONES[seed % len(SKIN_TONES)]
    return {"skin": skin, "skin_d": skin_d, "hair": (seed >> 3) % 3, "beard": bool((seed >> 5) % 3),
            "number": SHIRT_NUMBERS.get(player.profile.position, 10)}


def compare_board(rows):
    players, wins = [], [0] * len(rows)
    for i, r in enumerate(rows):
        p = r["player"]
        name = p.get_full_name() or p.username
        avatar = p.profile.avatar.url if p.profile.avatar else ""
        players.append({"name": name, "first": name.split()[0], "initial": name[:1], "avatar": avatar,
                        "position": r["position"] or "", "age": r["age"], "username": p.username,
                        "look": figure_look(p)})
    stats_out = []
    for key, label, decimals, suffix, counts in BOARD_STATS:
        values = [r[key] if r["allowed"] or key in ("goals", "assists") else "hidden" for r in rows]
        numbers = [v for v in values if isinstance(v, (int, float))]
        best = max(numbers) if numbers else None
        leaders = [i for i, v in enumerate(values) if isinstance(v, (int, float)) and v == best and best > 0]
        if counts and len(leaders) == 1 and len(numbers) > 1:
            wins[leaders[0]] += 1
        else:
            leaders = leaders if len(numbers) > 1 and len(leaders) < len(numbers) else []
        stats_out.append({"key": key, "label": label, "decimals": decimals, "suffix": suffix,
                          "values": values, "leaders": leaders})
    top = max(wins) if wins else 0
    for i, p in enumerate(players):
        p["wins"] = wins[i]
        p["winner"] = top > 0 and wins.count(top) == 1 and wins[i] == top
    return {"players": players, "stats": stats_out}
