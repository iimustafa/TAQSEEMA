"""A player's sporting journey, from real records only.

Two kinds of games exist on Taqseema:

* Open matches (matches.Match): the platform records who joined, who showed up, ratings and MVP votes. It does not
  record a score, goals or assists, so those are never shown for open matches (not even as zero).
* Tournament games (tournaments.Fixture): the organizer confirms a score, the line-up (Appearance) and the events
  (goals, assists, cards). Wins, draws, losses, goals, assists and clean sheets come only from these.

A tournament game linked to an open match is counted once, as the tournament game (it has the score); the open
match's ratings and MVP votes are attached to it.
"""
from collections import Counter, OrderedDict, defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, time
from functools import wraps

from django.db.models import Avg, Count, Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile
from bookings.models import Booking
from matches.models import Match, Participant, PlayerRating
from teams.models import Membership, Team
from tournaments.models import Appearance, Entry, Fixture, FixtureEvent, Tournament

from . import stats

DONE = Fixture.Status.COMPLETED
RESULT_LABELS = {"win": "فوز", "draw": "تعادل", "loss": "خسارة"}


def _aware(day):
    return timezone.make_aware(datetime.combine(day, time(12))) if day else None


@dataclass
class Game:
    """One completed game the player took part in."""
    when: datetime
    title: str
    url: str
    kind: str  # "match" | "tournament"
    place: str = ""
    my_team: str = ""
    opponent: str = ""
    score: str = ""  # "3 - 1", the player's side first
    result: str = ""  # win | draw | loss ("" when the platform has no score)
    penalties: str = ""
    goals: int | None = None  # None: not recorded for this kind of game
    assists: int | None = None
    yellow: int = 0
    red: int = 0
    rating: float | None = None
    mvp: bool = False
    absent: bool = False
    clean_sheet: bool = False
    tournament: Tournament | None = None
    match_id: int | None = None
    fixture_id: int | None = None

    @property
    def result_label(self):
        return RESULT_LABELS.get(self.result, "")


def _fixture_when(fixture):
    return fixture.scheduled_at or fixture.confirmed_at or _aware(fixture.tournament.starts_on)


_MEMO = ContextVar("taqseema_player_memo", default=None)


def memo_for(user):
    """The per-page store for this player, or None outside ``cached()``."""
    pages = _MEMO.get()
    return None if pages is None else pages.setdefault(user.pk, {})


@contextmanager
def cached():
    """While a page is drawn, each player's games and MVP awards are worked out once and shared by its sections.
    Only inside this block: anything that changes data and reads it back stays fresh."""
    token = _MEMO.set({}) if _MEMO.get() is None else None
    try:
        yield
    finally:
        if token is not None:
            _MEMO.reset(token)


def cached_page(view):
    """Draw a view inside ``cached()``."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        with cached():
            return view(*args, **kwargs)
    return wrapper


def tournament_games(user):
    """Confirmed tournament games the player was in the line-up for, newest first."""
    memo = memo_for(user)
    if memo is None:
        return _tournament_games(user)
    if "cup" not in memo:
        memo["cup"] = _tournament_games(user)
    return list(memo["cup"])


def _tournament_games(user):
    appearances = list(
        Appearance.objects.filter(player=user, fixture__status=DONE, fixture__is_bye=False, fixture__walkover=False)
        .select_related("fixture__tournament", "fixture__home__team", "fixture__away__team", "fixture__stadium")
    )
    if not appearances:
        return []
    ids = [a.fixture_id for a in appearances]
    events = defaultdict(Counter)
    for row in FixtureEvent.objects.filter(player=user, fixture_id__in=ids).values("fixture", "kind").annotate(n=Count("pk")):
        events[row["fixture"]][row["kind"]] += row["n"]
    assists = dict(FixtureEvent.objects.filter(assist=user, fixture_id__in=ids).values_list("fixture").annotate(n=Count("pk")))
    linked = [a.fixture.match_id for a in appearances if a.fixture.match_id]
    ratings = dict(PlayerRating.objects.filter(rated=user, match_id__in=linked).values_list("match").annotate(avg=Avg("score")))
    mvp_matches = {m.pk for m in stats.mvp_awards(user)} if linked else set()
    games = []
    for a in appearances:
        f = a.fixture
        home = a.entry_id == f.home_id
        mine, theirs = (f.home_score, f.away_score) if home else (f.away_score, f.home_score)
        my_entry, other = (f.home, f.away) if home else (f.away, f.home)
        result = "win" if mine > theirs else "loss" if mine < theirs else "draw"
        penalties = ""
        if mine == theirs and f.home_penalties is not None:
            mp, tp = (f.home_penalties, f.away_penalties) if home else (f.away_penalties, f.home_penalties)
            penalties = f"ترجيح {mp} - {tp}" + (" لصالحكم" if f.winner_id == my_entry.pk else "")
        kinds = events.get(f.pk, Counter())
        rating = ratings.get(f.match_id)
        games.append(Game(
            when=_fixture_when(f), title=f"{f.tournament} · {f.tournament.round_name(f.round)}", url=f.get_absolute_url(),
            kind="tournament", place=f.stadium.name if f.stadium else "", my_team=str(my_entry.team), opponent=str(other.team),
            score=f"{mine} - {theirs}", result=result, penalties=penalties,
            goals=kinds["goal"], assists=assists.get(f.pk, 0), yellow=kinds["yellow"], red=kinds["red"],
            rating=round(rating, 1) if rating is not None else None,
            mvp=f.mvp_id == user.pk or f.match_id in mvp_matches, clean_sheet=theirs == 0,
            tournament=f.tournament, match_id=f.match_id, fixture_id=f.pk,
        ))
    games.sort(key=lambda g: g.when, reverse=True)
    return games


def open_games(user, now=None, skip_matches=()):
    """Open matches the player joined that have ended (no score is recorded for these), newest first."""
    now = now or timezone.now()
    entries = list(
        Participant.objects.filter(player=user, status=Participant.Status.JOINED, match__status=Match.Status.OPEN,
                                   match__end__lte=now)
        .exclude(match_id__in=list(skip_matches))
        .select_related("match", "match__stadium").order_by("-match__start")
    )
    if not entries:
        return []
    ids = [e.match_id for e in entries]
    ratings = dict(PlayerRating.objects.filter(rated=user, match_id__in=ids).values_list("match").annotate(avg=Avg("score")))
    mvp_matches = {m.pk for m in stats.mvp_awards(user, now)}
    out = []
    for e in entries:
        rating = ratings.get(e.match_id)
        out.append(Game(
            when=e.match.start, title=e.match.display_title, url=e.match.get_absolute_url(), kind="match",
            place=e.match.stadium.name, my_team=e.get_side_display() if e.side else "",
            rating=round(rating, 1) if rating is not None else None, mvp=e.match_id in mvp_matches, absent=e.no_show,
            match_id=e.match_id,
        ))
    return out


def completed_games(user, now=None):
    """Every completed game, newest first, each counted once."""
    cup = tournament_games(user)
    linked = {g.match_id for g in cup if g.match_id}
    games = cup + open_games(user, now, skip_matches=linked)
    games.sort(key=lambda g: g.when, reverse=True)
    return games


@dataclass
class Record:
    """Numbers from tournament games (the only games with scores and events)."""
    games: int = 0
    won: int = 0
    drawn: int = 0
    lost: int = 0
    goals: int = 0
    assists: int = 0
    yellow: int = 0
    red: int = 0
    clean_sheets: int = 0
    mvp: int = 0
    tournaments: int = 0
    hat_tricks: int = 0
    best_game_goals: int = 0
    form: list = field(default_factory=list)  # last five results, newest first

    @property
    def tracked(self):
        return self.games > 0

    @property
    def win_rate(self):
        return round(100 * self.won / self.games) if self.games else None


def record(games):
    cup = [g for g in games if g.kind == "tournament"]
    r = Record(games=len(cup))
    for g in cup:
        r.won += g.result == "win"
        r.drawn += g.result == "draw"
        r.lost += g.result == "loss"
        r.goals += g.goals
        r.assists += g.assists
        r.yellow += g.yellow
        r.red += g.red
        r.clean_sheets += g.clean_sheet
        r.mvp += g.mvp
        r.hat_tricks += g.goals >= 3
        r.best_game_goals = max(r.best_game_goals, g.goals)
    r.tournaments = len({g.tournament.pk for g in cup})
    r.form = [g.result for g in cup[:5]]
    return r


def _involved_entries(user):
    """Tournament entries the player is linked to: line-ups they appeared in, and their current teams' entries."""
    appeared = set(Appearance.objects.filter(player=user).values_list("entry_id", flat=True))
    teams = Membership.objects.filter(player=user).values("team_id")
    current = set(Entry.objects.filter(team_id__in=teams, status=Entry.Status.APPROVED).values_list("pk", flat=True))
    return appeared | current


def finishes(user):
    """Finished tournaments the player's team won or lost the final of: [(tournament, "champion"|"runner_up", final)]."""
    entries = _involved_entries(user)
    if not entries:
        return []
    out = []
    tournaments = Tournament.objects.filter(status=Tournament.Status.FINISHED, entries__pk__in=entries).distinct()
    for t in tournaments.select_related("champion__team"):
        final = t.fixtures.filter(status=DONE).order_by("-round").first()
        if final is None:
            continue
        if t.champion_id in entries:
            out.append((t, "champion", final))
        elif final.winner_id and ({final.home_id, final.away_id} - {final.winner_id}) & entries:
            out.append((t, "runner_up", final))
    out.sort(key=lambda row: row[2].confirmed_at or _aware(row[0].ends_on), reverse=True)
    return out


def top_scorer_titles(user):
    """Finished tournaments where the player scored the most goals (ties share it, at least one goal)."""
    played = Tournament.objects.filter(status=Tournament.Status.FINISHED, fixtures__appearances__player=user).distinct()
    out = []
    for t in played:
        goals = Counter(dict(FixtureEvent.objects.filter(fixture__tournament=t, fixture__status=DONE, kind=FixtureEvent.Kind.GOAL)
                             .values_list("player").annotate(n=Count("pk"))))
        if goals and goals.get(user.pk, 0) and goals[user.pk] == max(goals.values()):
            final = t.fixtures.filter(status=DONE).order_by("-round").first()
            out.append((t, goals[user.pk], final.confirmed_at if final and final.confirmed_at else _aware(t.ends_on)))
    return out


def by_tournament(games, user):
    """Per tournament: games, goals, assists and how far the team went."""
    places = {t.pk: kind for t, kind, _ in finishes(user)}
    rows = OrderedDict()
    for g in games:
        if g.kind != "tournament":
            continue
        row = rows.setdefault(g.tournament.pk, {"tournament": g.tournament, "games": 0, "goals": 0, "assists": 0,
                                               "won": 0, "finish": places.get(g.tournament.pk, "")})
        row["games"] += 1
        row["goals"] += g.goals
        row["assists"] += g.assists
        row["won"] += g.result == "win"
    return list(rows.values())


def rating_trend(user, months=6, now=None):
    """Average rating received per month, for the last ``months`` months that have ratings."""
    now = now or timezone.now()
    start = (now.replace(day=1) - timezone.timedelta(days=31 * (months - 1))).replace(day=1)
    rows = defaultdict(list)
    for created, score in PlayerRating.objects.filter(rated=user, created_at__gte=start).values_list("created_at", "score"):
        local = timezone.localtime(created)
        rows[(local.year, local.month)].append(score)
    out = []
    for (year, month), scores in sorted(rows.items()):
        avg = sum(scores) / len(scores)
        out.append({"month": datetime(year, month, 1), "avg": round(avg, 1), "count": len(scores), "pct": round(avg * 20)})
    return out


# ---- What the passport shows, position by position -----------------------------------------------------------

POSITION_FOCUS = {
    Profile.Position.FORWARD: ("goals", "assists", "mvp", "played"),
    Profile.Position.MIDFIELDER: ("assists", "goals", "played", "rating"),
    Profile.Position.DEFENDER: ("played", "win_rate", "clean_sheets", "rating"),
    Profile.Position.GOALKEEPER: ("played", "clean_sheets", "win_rate", "rating"),
}
DEFAULT_FOCUS = ("played", "goals", "assists", "rating")
CUP_ONLY = "تنحسب من مباريات البطولات بس"


def focus(profile, numbers, rec):
    """The four numbers that matter most for the player's position. A number the platform doesn't record for this
    player yet has value None and a note, never a made-up zero."""
    cards = {
        "played": ("المباريات", numbers["played"], ""),
        "rating": ("متوسط التقييم", numbers["rating"], "" if numbers["rating"] is not None else "ما عنده تقييمات للحين"),
        "mvp": ("أفضل لاعب", numbers["mvp"], ""),
        "goals": ("الأهداف", rec.goals if rec.tracked else None, "" if rec.tracked else CUP_ONLY),
        "assists": ("صناعة الأهداف", rec.assists if rec.tracked else None, "" if rec.tracked else CUP_ONLY),
        "clean_sheets": ("مباريات بشباك نظيفة", rec.clean_sheets if rec.tracked else None, "" if rec.tracked else CUP_ONLY),
        "win_rate": ("نسبة الفوز", f"{rec.win_rate}%" if rec.tracked else None, "" if rec.tracked else CUP_ONLY),
    }
    keys = POSITION_FOCUS.get(profile.position, DEFAULT_FOCUS)
    return [{"key": k, "label": cards[k][0], "value": cards[k][1], "note": cards[k][2]} for k in keys]


def overview(user, now=None):
    """Everything numeric about the player, computed once per request."""
    now = now or timezone.now()
    numbers = stats.summary(user, now)
    games = completed_games(user, now)
    rec = record(games)
    counted = set(Participant.objects.filter(
        player=user, status=Participant.Status.JOINED, match__status=Match.Status.OPEN, match__end__lte=now, no_show=False,
    ).values_list("match_id", flat=True))
    # Tournament games not already counted as an attended open match are added to "played"; their MVP awards too.
    extra = [g for g in games if g.kind == "tournament" and g.match_id not in counted]
    open_mvps = {m.pk for m in stats.mvp_awards(user, now)}
    numbers = {**numbers,
               "played": numbers["played"] + len(extra),
               "mvp": numbers["mvp"] + sum(1 for g in games if g.kind == "tournament" and g.mvp and g.match_id not in open_mvps),
               "titles": sum(1 for _, kind, _ in finishes(user) if kind == "champion") or numbers["titles"],
               "tournaments": rec.tournaments}
    return {"numbers": numbers, "games": games, "record": rec}


# ---- Match history ---------------------------------------------------------------------------------------------

def _team_fixtures(user):
    teams = Membership.objects.filter(player=user).values("team_id")
    return Fixture.objects.filter(
        Q(home__team_id__in=teams, home__status=Entry.Status.APPROVED) | Q(away__team_id__in=teams, away__status=Entry.Status.APPROVED),
        is_bye=False,
    ).select_related("tournament", "home__team", "away__team", "stadium")


def _fixture_row(f, user_teams, status_label=""):
    home = f.home and f.home.team_id in user_teams
    mine, other = (f.home, f.away) if home else (f.away, f.home)
    return {
        "when": f.scheduled_at, "title": f"{f.tournament} · {f.tournament.round_name(f.round)}", "url": f.get_absolute_url(),
        "kind": "tournament", "place": f.stadium.name if f.stadium else "", "my_team": str(mine.team) if mine else "",
        "opponent": str(other.team) if other else "يتحدد", "status_label": status_label or f.get_status_display(),
    }


def upcoming_rows(user, now=None):
    now = now or timezone.now()
    rows = []
    for e in (Participant.objects.filter(player=user, status__in=[Participant.Status.JOINED, Participant.Status.WAITING],
                                         match__status=Match.Status.OPEN, match__end__gt=now)
              .select_related("match", "match__stadium").order_by("match__start")):
        rows.append({"when": e.match.start, "title": e.match.display_title, "url": e.match.get_absolute_url(), "kind": "match",
                     "place": e.match.stadium.name, "my_team": e.get_side_display() if e.side else "",
                     "status_label": f"قائمة الانتظار #{e.waiting_position()}" if e.is_waiting else "منضم"})
    user_teams = set(Membership.objects.filter(player=user).values_list("team_id", flat=True))
    for f in _team_fixtures(user).filter(status__in=[Fixture.Status.SCHEDULED, Fixture.Status.POSTPONED],
                                         tournament__status__in=[Tournament.Status.UPCOMING, Tournament.Status.ONGOING],
                                         home__isnull=False, away__isnull=False).filter(Q(scheduled_at__gt=now) | Q(scheduled_at__isnull=True)):
        rows.append(_fixture_row(f, user_teams))
    far = timezone.make_aware(datetime(9999, 1, 1)) if timezone.is_aware(now) else datetime(9999, 1, 1)
    rows.sort(key=lambda r: r["when"] or far)
    return rows


def cancelled_rows(user):
    rows = []
    for e in (Participant.objects.filter(player=user, match__status=Match.Status.CANCELLED)
              .exclude(status__in=[Participant.Status.LEFT, Participant.Status.REMOVED])
              .select_related("match", "match__stadium").order_by("-match__start")):
        rows.append({"when": e.match.start, "title": e.match.display_title, "url": e.match.get_absolute_url(), "kind": "match",
                     "place": e.match.stadium.name, "status_label": "انلغت", "reason": e.match.cancel_reason})
    user_teams = set(Membership.objects.filter(player=user).values_list("team_id", flat=True))
    for f in _team_fixtures(user).filter(Q(status=Fixture.Status.CANCELLED) | Q(tournament__status=Tournament.Status.CANCELLED)):
        rows.append({**_fixture_row(f, user_teams, "انلغت"), "reason": f.note})
    rows.sort(key=lambda r: r["when"] or timezone.now(), reverse=True)
    return rows


# ---- Timeline ----------------------------------------------------------------------------------------------------

def timeline(user, games, achievements=(), limit=30):
    """The player's journey, newest first: games, MVP awards, teams joined, tournaments, achievements."""
    items = []
    seen_cups = set()
    for g in reversed(games):  # oldest first, so the first game of each tournament is found
        if g.absent:
            continue
        if g.kind == "tournament":
            if g.tournament.pk not in seen_cups:
                seen_cups.add(g.tournament.pk)
                items.append({"when": g.when, "icon": "♜", "text": f"أول مباراة له في {g.tournament}", "url": g.tournament.get_absolute_url()})
            text = f"{g.my_team} {g.score} {g.opponent}"
            if g.goals:
                text += f" · سجّل {g.goals}" + (" أهداف" if 3 <= g.goals <= 10 else " هدف")
            items.append({"when": g.when, "icon": "⚽", "text": text, "url": g.url})
        else:
            items.append({"when": g.when, "icon": "⚽", "text": f"لعب {g.title}", "url": g.url})
        if g.mvp:
            items.append({"when": g.when, "icon": "♛", "text": f"أفضل لاعب في {g.title if g.kind == 'match' else g.my_team + ' × ' + g.opponent}", "url": g.url})
    for m in Membership.objects.filter(player=user).select_related("team"):
        items.append({"when": m.joined_at, "icon": "◉", "text": f"انضم لفريق {m.team}", "url": m.team.get_absolute_url()})
    for a in achievements:
        rule = a.rule
        if rule:
            items.append({"when": a.earned_at, "icon": rule.icon, "text": f"فتح إنجاز «{rule.name}»", "url": a.url})
    items.sort(key=lambda i: i["when"], reverse=True)
    return items[:limit]


def team_history(user):
    """Current teams, and teams the player appeared for in tournaments but has since left."""
    current = list(Membership.objects.filter(player=user).select_related("team"))
    ids = {m.team_id for m in current}
    past = list(Team.objects.filter(tournament_entries__appearances__player=user).exclude(pk__in=ids).distinct())
    return current, past


def bookings_upcoming(user, now=None, limit=4):
    now = now or timezone.now()
    return list(Booking.objects.active().filter(player=user, end__gt=now).select_related("stadium").order_by("start")[:limit])


def passport_url(user):
    return reverse("passport", args=[user.username])
