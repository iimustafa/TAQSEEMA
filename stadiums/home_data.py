"""Real numbers for the homepage: what's being played right now, latest results, the table and each city's
upcoming matches. Everything here is public (approved stadiums, open matches, published tournaments)."""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from accounts.models import User
from matches.models import Match
from tournaments.models import Fixture, Tournament

from .models import Stadium

PUBLIC_TOURNAMENTS = Q(tournament__status__in=[Tournament.Status.ONGOING, Tournament.Status.FINISHED])


def pulse():
    """The four headline numbers."""
    now = timezone.now()
    return {
        "stadiums": Stadium.objects.public().count(),
        "players": User.objects.filter(role=User.Role.PLAYER, is_active=True).count(),
        "played": Match.objects.ended(now).count() + Fixture.objects.filter(PUBLIC_TOURNAMENTS, status=Fixture.Status.COMPLETED, is_bye=False).count(),
        "cities": Stadium.objects.public().values("city").distinct().count(),
    }


def live_now(now=None):
    """An open match being played at this moment, with how far into it we are."""
    now = now or timezone.now()
    match = (Match.objects.live().filter(start__lte=now, end__gt=now, stadium__in=Stadium.objects.public())
             .with_counts().select_related("stadium").order_by("start").first())
    if match:
        match.minute = max(1, min(90, int((now - match.start).total_seconds() // 60)))
    return match


def standings(limit=6):
    """A league table from every completed tournament game: 3 points a win, 1 a draw (on the score)."""
    rows = defaultdict(lambda: {"team": None, "p": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "form": []})
    games = (Fixture.objects.filter(PUBLIC_TOURNAMENTS, status=Fixture.Status.COMPLETED, is_bye=False, walkover=False,
                                    home__isnull=False, away__isnull=False, home_score__isnull=False, away_score__isnull=False)
             .select_related("home__team", "away__team").order_by("scheduled_at", "pk"))
    for game in games:
        for mine, theirs, side in ((game.home_score, game.away_score, game.home), (game.away_score, game.home_score, game.away)):
            row = rows[side.team_id]
            row["team"] = side.team
            row["p"] += 1
            row["gf"] += mine
            row["ga"] += theirs
            result = "W" if mine > theirs else "L" if mine < theirs else "D"
            row[{"W": "w", "L": "l", "D": "d"}[result]] += 1
            row["form"].append(result)
    table = []
    for row in rows.values():
        row["pts"] = row["w"] * 3 + row["d"]
        row["gd"] = row["gf"] - row["ga"]
        row["form"] = row["form"][-5:]
        table.append(row)
    table.sort(key=lambda r: (-r["pts"], -r["gd"], -r["gf"], r["team"].name))
    return table[:limit]


def city_board(now=None, per_city=4, cities=8):
    """Upcoming open matches for the next week, grouped by city (busiest cities first)."""
    now = now or timezone.now()
    matches = (Match.objects.upcoming(now).filter(start__lte=now + timedelta(days=7), stadium__in=Stadium.objects.public())
               .with_counts().select_related("stadium").order_by("start"))
    board = defaultdict(list)
    for match in matches:
        board[match.stadium.city].append(match)
    ordered = sorted(board.items(), key=lambda item: -len(item[1]))[:cities]
    return [{"city": city, "count": len(rows), "matches": rows[:per_city]} for city, rows in ordered]
