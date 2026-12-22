"""Tournaments: lifecycle, registration, the knockout draw, fixtures and results.

Every rule lives here (the views only call these functions), checked on the server with the rows locked where
two people could act at once. Notifications are sent after the change commits (tournaments.notices), so a
failed notification never undoes a registration or a result.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from notifications import routing
from notifications.services import after_commit
from teams.models import Membership

from . import bracket as bk
from . import notices
from .models import Appearance, Entry, Fixture, FixtureEvent, Tournament, TournamentLog

Status = Tournament.Status
FStatus = Fixture.Status


class TournamentError(Exception):
    pass


def can_organize(user):
    return user.is_authenticated and (user.is_organizer or user.is_staff or user.is_superuser)


def _require_organizer(tournament, user, message="هالإجراء لمنظم البطولة بس."):
    if not tournament.is_managed_by(user):
        raise TournamentError(message)


def _lock(tournament):
    return Tournament.objects.select_for_update().get(pk=tournament.pk)


def log(tournament, action, by=None, summary="", **data):
    TournamentLog.objects.create(tournament=tournament, action=action, by=by, summary=summary[:250], data=data)


def _team_members(team):
    return [m.player for m in team.memberships.select_related("player")]


# ---- lifecycle ----

def open_registration(tournament, *, by):
    _require_organizer(tournament, by, "فتح التسجيل للمنظم بس.")
    tournament.refresh_from_db()
    if tournament.status not in (Status.DRAFT, Status.CLOSED):
        raise TournamentError("التسجيل مفتوح أو البطولة بدأت.")
    if tournament.status == Status.CLOSED and tournament.fixtures.exists():
        raise TournamentError("القرعة انسحبت. ما تقدر ترجع تفتح التسجيل.")
    if tournament.registration_closes < timezone.localdate():
        raise TournamentError("آخر يوم للتسجيل فات. عدّل التاريخ أول.")
    tournament.status = Status.OPEN
    tournament.save(update_fields=["status"])
    log(tournament, "registration_opened", by)


def close_registration(tournament, *, by=None):
    """Stop taking registrations (the organizer, or the scheduler once the last day has passed)."""
    if by is not None:
        _require_organizer(tournament, by, "قفل التسجيل للمنظم بس.")
    tournament.refresh_from_db()
    if tournament.status != Status.OPEN:
        raise TournamentError("التسجيل مو مفتوح.")
    tournament.status = Status.CLOSED
    tournament.save(update_fields=["status"])
    log(tournament, "registration_closed", by)
    after_commit(lambda: notices.registration_closed(tournament))


def cancel(tournament, *, by, reason=""):
    _require_organizer(tournament, by, "إلغاء البطولة للمنظم بس.")
    reason = (reason or "").strip()[:250]
    if not reason:
        raise TournamentError("اكتب سبب الإلغاء عشان يوصل للفرق.")
    with transaction.atomic():
        tournament = _lock(tournament)
        if tournament.is_over:
            raise TournamentError("البطولة انتهت أو انلغت من قبل.")
        tournament.status = Status.CANCELLED
        tournament.cancel_reason = reason
        tournament.save(update_fields=["status", "cancel_reason"])
        log(tournament, "cancelled", by, reason)
        from market.services import event_cancelled

        event_cancelled(tournament=tournament, reason=reason)
    after_commit(lambda: notices.tournament_cancelled(tournament))
    return tournament


# ---- registration ----

def check_team_eligible(tournament, team, *, exclude_entry=None):
    """Why a team can't take part, or None. Used when registering and when approving."""
    if not team.is_active:
        return "الفريق موقوف."
    if team.sport != tournament.sport:
        return f"البطولة لـ{tournament.get_sport_display()} وفريقك {team.get_sport_display()}."
    count = team.memberships.count()
    if count < tournament.min_players:
        return f"لازم يكون في فريقك {tournament.min_players} لاعبين على الأقل. عندك {count}."
    if tournament.max_players and count > tournament.max_players:
        return f"البطولة تسمح بـ{tournament.max_players} لاعب بالفريق كحد أعلى. عندك {count}."
    # A player plays for one team per tournament.
    others = tournament.active_entries().exclude(team=team)
    if exclude_entry is not None:
        others = others.exclude(pk=exclude_entry.pk)
    shared = Membership.objects.filter(team__in=others.values("team"), player__in=team.memberships.values("player")).select_related("player", "team")
    clash = shared.first()
    if clash:
        return f"{clash.player} مسجّل مع {clash.team} في نفس البطولة. اللاعب يلعب مع فريق واحد بس."
    return None


def register(tournament, team, *, by, today=None):
    if not team.is_captain(by):
        raise TournamentError("تسجيل الفريق يكون من القائد.")
    if not tournament.registration_open(today):
        raise TournamentError("التسجيل مقفل لهالبطولة.")
    problem = check_team_eligible(tournament, team)
    if problem:
        raise TournamentError(problem)
    with transaction.atomic():
        locked = _lock(tournament)
        if locked.active_entries().count() >= locked.max_teams:
            raise TournamentError("البطولة اكتملت.")
        status = Entry.Status.PENDING if locked.requires_approval else Entry.Status.APPROVED
        try:
            with transaction.atomic():
                entry = Entry.objects.create(tournament=locked, team=team, registered_by=by, status=status)
        except IntegrityError:
            raise TournamentError("فريقك مسجّل في البطولة من قبل.")
        log(locked, "registered", by, str(team), entry=entry.pk, status=status)
    after_commit(lambda: notices.registered(entry, by))
    return entry


def withdraw(tournament, team, *, by):
    """The captain pulls the team out, any time before the draw. The entry stays in the history as withdrawn."""
    if not team.is_captain(by):
        raise TournamentError("سحب الفريق يكون من القائد.")
    tournament.refresh_from_db()
    if tournament.status not in (Status.OPEN, Status.CLOSED) or tournament.fixtures.exists():
        raise TournamentError("ما تقدر تنسحب بعد نزول القرعة. كلّم المنظم.")
    with transaction.atomic():
        entry = Entry.objects.select_for_update().filter(tournament=tournament, team=team, status__in=Entry.ACTIVE).first()
        if entry is None:
            raise TournamentError("فريقك مو مسجّل في البطولة.")
        entry.status = Entry.Status.WITHDRAWN
        entry.withdrawn_at = timezone.now()
        entry.seed = None
        entry.save(update_fields=["status", "withdrawn_at", "seed"])
        log(tournament, "withdrawn", by, str(team), entry=entry.pk)
    after_commit(lambda: routing.tournament_withdrawn(tournament, team))
    return entry


def decide(entry, *, by, approve, note=""):
    """The organizer approves or rejects a pending registration."""
    tournament = entry.tournament
    _require_organizer(tournament, by, "قبول الفرق للمنظم بس.")
    with transaction.atomic():
        locked = _lock(tournament)
        if locked.status not in (Status.OPEN, Status.CLOSED) or locked.fixtures.exists():
            raise TournamentError("القرعة انسحبت، ما تقدر تغيّر الفرق.")
        entry = Entry.objects.select_for_update().select_related("team").get(pk=entry.pk)
        if entry.status != Entry.Status.PENDING:
            raise TournamentError("هالطلب انرد عليه من قبل.")
        if approve:
            if locked.approved_entries().count() >= locked.max_teams:
                raise TournamentError("البطولة وصلت أقصى عدد فرق.")
            problem = check_team_eligible(locked, entry.team, exclude_entry=entry)
            if problem:
                raise TournamentError(f"ما يصلح الحين: {problem}")
        entry.status = Entry.Status.APPROVED if approve else Entry.Status.REJECTED
        entry.note = (note or "").strip()[:250]
        entry.decided_by = by
        entry.decided_at = timezone.now()
        entry.save(update_fields=["status", "note", "decided_by", "decided_at"])
        log(locked, "approved" if approve else "rejected", by, str(entry.team), entry=entry.pk)
    after_commit(lambda: notices.decided(entry))
    return entry


def set_seeds(tournament, *, by, seeds):
    """Manual seeding: ``seeds`` maps entry id → seed number (or None)."""
    _require_organizer(tournament, by)
    if tournament.fixtures.exists():
        raise TournamentError("القرعة انسحبت. أعد تعيينها أول لو تبي تغيّر التصنيف.")
    entries = {e.pk: e for e in tournament.approved_entries()}
    values = [v for k, v in seeds.items() if k in entries and v]
    if len(values) != len(set(values)):
        raise TournamentError("كل فريق لازم يكون له تصنيف مختلف.")
    if any(v < 1 or v > len(entries) for v in values):
        raise TournamentError(f"التصنيف من ١ إلى {len(entries)}.")
    with transaction.atomic():
        for pk, entry in entries.items():
            entry.seed = seeds.get(pk) or None
            entry.save(update_fields=["seed"])
        log(tournament, "seeded", by, seeds={str(k): v for k, v in seeds.items()})


# ---- the draw ----

def _draw_ready(tournament):
    if tournament.status not in (Status.OPEN, Status.CLOSED):
        raise TournamentError("القرعة تنسحب بعد التسجيل وقبل ما تبدأ البطولة.")
    if tournament.fixtures.exists():
        raise TournamentError("القرعة منسحبة من قبل. أعد تعيينها لو تبي قرعة جديدة.")
    if tournament.entries.filter(status=Entry.Status.PENDING).exists():
        raise TournamentError("فيه طلبات تسجيل تنتظر ردك. اقبلها أو ارفضها أول.")
    entries = list(tournament.approved_entries().select_related("team"))
    if len(entries) < max(2, tournament.min_teams):
        raise TournamentError(f"تحتاج {max(2, tournament.min_teams)} فرق على الأقل عشان تبدأ. عندك {len(entries)}.")
    if len(entries) > tournament.max_teams:
        raise TournamentError("عدد الفرق أكثر من الحد.")
    return entries


def preview(tournament, *, by, seed=None):
    """The draw as it would be, without saving anything: {"seed", "signature", "size", "rounds", "games"}."""
    _require_organizer(tournament, by, "القرعة للمنظم بس.")
    entries = _draw_ready(tournament)
    seed = seed or bk.new_seed()
    try:
        size, games = bk.plan(bk.order_entries(entries, seeding=tournament.seeding, seed=seed))
    except bk.BracketError as error:
        raise TournamentError(str(error))
    return {"seed": seed, "signature": bk.signature(entries), "size": size, "rounds": bk.rounds_for(size), "games": games,
            "byes": sum(1 for g in games if g[2] is None)}


def confirm_draw(tournament, *, by, seed, signature=None):
    """Save the previewed draw: create every fixture of every round, push bye teams to round two, publish."""
    _require_organizer(tournament, by, "القرعة للمنظم بس.")
    with transaction.atomic():
        tournament = _lock(tournament)
        entries = _draw_ready(tournament)
        if signature is not None and signature != bk.signature(entries):
            raise TournamentError("تغيّرت الفرق أو التصنيف بعد المعاينة. اعرض القرعة من جديد.")
        try:
            size, games = bk.plan(bk.order_entries(entries, seeding=tournament.seeding, seed=seed))
        except bk.BracketError as error:
            raise TournamentError(str(error))
        tournament.bracket_size = size
        tournament.status = Status.UPCOMING
        tournament.bracket_published_at = timezone.now()
        tournament.save(update_fields=["bracket_size", "status", "bracket_published_at"])
        for rnd in range(1, tournament.rounds + 1):
            Fixture.objects.bulk_create([
                Fixture(tournament=tournament, round=rnd, slot=slot, stadium=tournament.stadium)
                for slot in range(size // 2 ** rnd)
            ])
        for slot, home, away in games:
            fixture = Fixture.objects.get(tournament=tournament, round=1, slot=slot)
            fixture.home, fixture.away = home, away
            if away is None:
                fixture.winner, fixture.is_bye, fixture.status = home, True, FStatus.COMPLETED
                fixture.confirmed_at = timezone.now()
            fixture.save()
            if fixture.is_bye:
                _advance(fixture)
        log(tournament, "drawn", by, f"{len(entries)} فرق، جدول {size}", seed=seed, seeding=tournament.seeding,
            games=[[slot, home.pk, away.pk if away else None] for slot, home, away in games])
    after_commit(lambda: notices.bracket_published(tournament))
    return tournament


def start(tournament, *, by, seed=None):
    """Close registration (if open) and publish a draw in one go."""
    _require_organizer(tournament, by, "بدء البطولة للمنظم بس.")
    if tournament.status not in (Status.OPEN, Status.CLOSED):
        raise TournamentError("البطولة لازم يكون تسجيلها مفتوح أو مقفل عشان تبدأ.")
    return confirm_draw(tournament, by=by, seed=seed or bk.new_seed())


def reset_draw(tournament, *, by, confirm_name=""):
    """Throw the draw away and go back to closed registration.

    Allowed until the final is decided. If any result was entered, the organizer must type the tournament name,
    and every fixture, score and event is copied into the tournament log first, so nothing is lost.
    """
    _require_organizer(tournament, by, "إعادة القرعة للمنظم بس.")
    with transaction.atomic():
        tournament = _lock(tournament)
        if tournament.status not in (Status.UPCOMING, Status.ONGOING):
            raise TournamentError("ما فيه قرعة جارية تنعاد.")
        played = tournament.fixtures.filter(is_bye=False).filter(Q(status=FStatus.COMPLETED) | Q(home_score__isnull=False))
        if played.exists() and confirm_name.strip() != tournament.name:
            raise TournamentError("فيه نتائج مسجلة. اكتب اسم البطولة بالضبط عشان تأكد إعادة القرعة.")
        snapshot = [{
            "round": f.round, "slot": f.slot, "home": str(f.home.team) if f.home else None, "away": str(f.away.team) if f.away else None,
            "status": f.status, "score": [f.home_score, f.away_score], "penalties": [f.home_penalties, f.away_penalties],
            "winner": str(f.winner.team) if f.winner else None, "events": [
                [e.kind, e.side, e.player_id, e.assist_id, e.minute] for e in f.events.all()],
        } for f in tournament.fixtures.select_related("home__team", "away__team", "winner__team").prefetch_related("events")]
        log(tournament, "draw_reset", by, "إعادة القرعة", fixtures=snapshot)
        tournament.fixtures.all().delete()
        tournament.bracket_size = None
        tournament.bracket_published_at = None
        tournament.champion = None
        tournament.status = Status.CLOSED
        tournament.save(update_fields=["bracket_size", "bracket_published_at", "champion", "status"])
    after_commit(lambda: notices.draw_reset(tournament))
    return tournament


# ---- fixtures ----

def _require_live(tournament):
    if not tournament.is_live:
        raise TournamentError("البطولة مو جارية.")


def schedule(fixture, *, by, when, stadium=None):
    tournament = fixture.tournament
    _require_organizer(tournament, by, "جدولة المباريات للمنظم بس.")
    _require_live(tournament)
    if fixture.is_confirmed:
        raise TournamentError("المباراة انتهت.")
    if fixture.status == FStatus.CANCELLED:
        raise TournamentError("المباراة ملغية. حدد الفائز إداريًا أو رجّعها مجدولة أول.")
    changed = fixture.scheduled_at is not None and fixture.scheduled_at != when
    fixture.scheduled_at = when
    if stadium is not None:
        fixture.stadium = stadium
    if fixture.status in (FStatus.POSTPONED, FStatus.ABANDONED):
        fixture.status = FStatus.SCHEDULED
    fixture.reminded_for = None
    fixture.save(update_fields=["scheduled_at", "stadium", "status", "reminded_for"])
    log(tournament, "scheduled", by, str(fixture), fixture=fixture.pk, at=when.isoformat())
    after_commit(lambda: notices.fixture_scheduled(fixture, changed=changed, when=when))
    return fixture


def set_fixture_status(fixture, *, by, status, note=""):
    """Postpone, mark abandoned, cancel, or put back to scheduled. A game without a confirmed result only."""
    tournament = fixture.tournament
    _require_organizer(tournament, by, "حالة المباريات للمنظم بس.")
    _require_live(tournament)
    if status not in (FStatus.SCHEDULED, FStatus.POSTPONED, FStatus.ABANDONED, FStatus.CANCELLED):
        raise TournamentError("الحالة غير معروفة.")
    if fixture.is_confirmed:
        raise TournamentError("النتيجة معتمدة. افتحها للتعديل أول.")
    if not fixture.ready:
        raise TournamentError("المباراة ما اكتمل طرفيها.")
    fixture.status = status
    fixture.note = (note or "").strip()[:250]
    fields = ["status", "note"]
    if status in (FStatus.ABANDONED, FStatus.CANCELLED):
        # A game that didn't finish has no result; the organizer replays it or awards it.
        fixture.home_score = fixture.away_score = fixture.home_penalties = fixture.away_penalties = None
        fields += ["home_score", "away_score", "home_penalties", "away_penalties"]
    fixture.save(update_fields=fields)
    log(tournament, f"fixture_{status}", by, str(fixture), fixture=fixture.pk, note=fixture.note)
    if status != FStatus.SCHEDULED:
        after_commit(lambda: notices.fixture_status(fixture))
    return fixture


def link_match(fixture, *, by, match):
    """Attach the open match where this game is played, so its player ratings count in the tournament."""
    tournament = fixture.tournament
    _require_organizer(tournament, by, "ربط المباريات للمنظم بس.")
    if match is None:
        fixture.match = None
        fixture.save(update_fields=["match"])
        return fixture
    if not fixture.home_id or not fixture.away_id:
        raise TournamentError("المباراة ما اكتمل طرفيها.")
    teams = {fixture.home.team_id, fixture.away.team_id}
    captains = {fixture.home.team.captain_id, fixture.away.team.captain_id}
    if match.organizer_id != tournament.organizer_id and match.organizer_id not in captains:
        raise TournamentError("المباراة لازم تكون من تنظيمك أو من تنظيم قائد أحد الفريقين.")
    if match.team_id and match.team_id not in teams:
        raise TournamentError("المباراة مربوطة بفريق ثاني.")
    if Fixture.objects.filter(match=match).exclude(pk=fixture.pk).exists():
        raise TournamentError("هالمباراة مربوطة بمباراة بطولة ثانية.")
    fixture.match = match
    fields = ["match"]
    if fixture.scheduled_at is None:
        fixture.scheduled_at = match.start
        fixture.stadium = match.stadium
        fields += ["scheduled_at", "stadium"]
    fixture.save(update_fields=fields)
    return fixture


# ---- results ----

def _number(value, label):
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise TournamentError(f"{label}: اكتب رقم.")
    if not 0 <= value <= 99:
        raise TournamentError(f"{label}: الرقم من ٠ إلى ٩٩.")
    return value


def _squad(entry):
    return set(entry.team.memberships.values_list("player_id", flat=True))


def _check_events(fixture, events, home_score, away_score):
    """Validate goals and cards: each player in their side's squad, assists from a teammate, goals within the score."""
    squads = {"home": _squad(fixture.home), "away": _squad(fixture.away)}
    goals = {"home": 0, "away": 0}
    reds = set()
    clean = []
    for event in events:
        kind, side = event.get("kind"), event.get("side")
        if kind not in FixtureEvent.Kind.values or side not in ("home", "away"):
            raise TournamentError("حدث غير مفهوم في المباراة.")
        player, assist = event.get("player"), event.get("assist") or None
        if player not in squads[side]:
            raise TournamentError("فيه لاعب في الأحداث مو من الفريق اللي اخترته.")
        if assist is not None:
            if kind != FixtureEvent.Kind.GOAL:
                raise TournamentError("صانع الهدف يكون مع الأهداف بس.")
            if assist == player or assist not in squads[side]:
                raise TournamentError("صانع الهدف لازم يكون زميل للهداف في نفس الفريق.")
        minute = event.get("minute")
        if minute not in (None, ""):
            minute = _number(minute, "الدقيقة")
            if minute < 1:
                raise TournamentError("الدقيقة من ١.")
        else:
            minute = None
        if kind == FixtureEvent.Kind.RED:
            if player in reds:
                raise TournamentError("نفس اللاعب ما ياخذ بطاقتين حمر في مباراة.")
            reds.add(player)
        scoring = side if kind == FixtureEvent.Kind.GOAL else ("away" if side == "home" else "home") if kind == FixtureEvent.Kind.OWN_GOAL else None
        if scoring:
            goals[scoring] += 1
        clean.append({"kind": kind, "side": side, "player_id": player, "assist_id": assist, "minute": minute})
    if goals["home"] > home_score or goals["away"] > away_score:
        raise TournamentError("عدد الأهداف المسجلة للاعبين أكثر من نتيجة المباراة.")
    return clean


def _played_elsewhere(fixture, player_ids, entry_by_player):
    """A player can't appear for two different teams in one tournament."""
    other = (Appearance.objects.filter(fixture__tournament=fixture.tournament, player_id__in=player_ids)
             .exclude(fixture=fixture).values_list("player_id", "entry_id"))
    for player_id, entry_id in other:
        if entry_by_player[player_id] != entry_id:
            raise TournamentError("فيه لاعب لعب مع فريق ثاني في نفس البطولة.")


def save_result(fixture, *, by, home_score, away_score, home_penalties=None, away_penalties=None,
                events=(), lineup=None, mvp=None, note="", confirm=False):
    """Save the score (and penalties if level), the goals/cards and who played. With confirm=True it becomes official.

    lineup: {"home": [player ids], "away": [player ids]}; scorers and carded players are added automatically.
    """
    tournament = fixture.tournament
    _require_organizer(tournament, by, "تسجيل النتائج للمنظم بس.")
    with transaction.atomic():
        fixture = Fixture.objects.select_for_update(of=("self", "tournament")).select_related(
            "tournament", "home__team", "away__team").get(pk=fixture.pk)
        tournament = fixture.tournament
        _require_live(tournament)
        if not fixture.ready:
            raise TournamentError("المباراة ما اكتمل طرفيها أو نتيجتها معتمدة.")
        if fixture.status in (FStatus.CANCELLED, FStatus.POSTPONED):
            raise TournamentError("المباراة ملغية أو مؤجلة. رجّعها مجدولة أو حدد الفائز إداريًا.")
        home_score, away_score = _number(home_score, "أهداف الفريق الأول"), _number(away_score, "أهداف الفريق الثاني")
        level = home_score == away_score
        has_pens = home_penalties not in (None, "") or away_penalties not in (None, "")
        if has_pens and not level:
            raise TournamentError("ركلات الترجيح تكون بس لو النتيجة تعادل.")
        if has_pens:
            home_penalties, away_penalties = _number(home_penalties, "ترجيح الفريق الأول"), _number(away_penalties, "ترجيح الفريق الثاني")
            if home_penalties == away_penalties:
                raise TournamentError("الترجيح ما ينتهي بتعادل.")
        else:
            home_penalties = away_penalties = None
        if confirm and level and not has_pens:
            raise TournamentError("النتيجة تعادل: اكتب نتيجة ركلات الترجيح عشان يتحدد المتأهل.")
        clean = _check_events(fixture, list(events), home_score, away_score)

        squads = {"home": _squad(fixture.home), "away": _squad(fixture.away)}
        picked = {"home": set(), "away": set()}
        for side in ("home", "away"):
            for pk in (lineup or {}).get(side, []):
                if pk not in squads[side]:
                    raise TournamentError("فيه لاعب في التشكيلة مو من الفريق.")
                picked[side].add(pk)
        for event in clean:
            picked[event["side"]].add(event["player_id"])
            if event["assist_id"]:
                picked[event["side"]].add(event["assist_id"])
        if picked["home"] & picked["away"]:
            raise TournamentError("لاعب ما يلعب للفريقين.")
        entry_by_player = {pk: fixture.home_id for pk in picked["home"]} | {pk: fixture.away_id for pk in picked["away"]}
        _played_elsewhere(fixture, list(entry_by_player), entry_by_player)
        if mvp is not None and mvp not in entry_by_player:
            raise TournamentError("أفضل لاعب لازم يكون من اللي لعبوا المباراة.")

        fixture.home_score, fixture.away_score = home_score, away_score
        fixture.home_penalties, fixture.away_penalties = home_penalties, away_penalties
        fixture.mvp_id = mvp
        fixture.note = (note or "").strip()[:250]
        fixture.walkover = False
        if fixture.status == FStatus.ABANDONED:
            fixture.status = FStatus.SCHEDULED
        fixture.save(update_fields=["home_score", "away_score", "home_penalties", "away_penalties", "mvp", "note", "walkover", "status"])
        fixture.events.all().delete()
        FixtureEvent.objects.bulk_create([FixtureEvent(fixture=fixture, **e) for e in clean])
        fixture.appearances.all().delete()
        Appearance.objects.bulk_create([Appearance(fixture=fixture, player_id=pk, entry_id=entry) for pk, entry in entry_by_player.items()])
        log(tournament, "result_saved", by, f"{fixture}: {home_score}-{away_score}", fixture=fixture.pk,
            penalties=[home_penalties, away_penalties], events=len(clean))
        if confirm:
            _confirm(fixture, by)
    if confirm:
        after_commit(lambda: notices.result_confirmed(fixture))
    after_commit(lambda: _award_achievements(fixture))
    return fixture


def confirm_result(fixture, *, by):
    """Make a saved result official: the winner is decided from the score (or penalties) and moves on."""
    _require_organizer(fixture.tournament, by, "اعتماد النتائج للمنظم بس.")
    with transaction.atomic():
        fixture = Fixture.objects.select_for_update(of=("self", "tournament")).select_related(
            "tournament", "home__team", "away__team").get(pk=fixture.pk)
        _require_live(fixture.tournament)
        if not fixture.ready:
            raise TournamentError("المباراة ما اكتمل طرفيها أو نتيجتها معتمدة.")
        if not fixture.has_draft_result:
            raise TournamentError("سجّل النتيجة أول.")
        if fixture.status in (FStatus.CANCELLED, FStatus.POSTPONED):
            raise TournamentError("المباراة ملغية أو مؤجلة.")
        if fixture.home_score == fixture.away_score and fixture.home_penalties is None:
            raise TournamentError("النتيجة تعادل: سجّل نتيجة الترجيح أول.")
        _confirm(fixture, by)
    after_commit(lambda: notices.result_confirmed(fixture))
    after_commit(lambda: _award_achievements(fixture))
    return fixture


def record_result(fixture, *, by, home_score, away_score, home_penalties=None, away_penalties=None, **extra):
    """Save and confirm in one step."""
    return save_result(fixture, by=by, home_score=home_score, away_score=away_score, home_penalties=home_penalties,
                       away_penalties=away_penalties, confirm=True, **extra)


def award_walkover(fixture, *, by, side, note=""):
    """Give the game to one side without a score (no-show, cancelled game, disqualification). Logged with the reason."""
    _require_organizer(fixture.tournament, by, "الفوز الإداري للمنظم بس.")
    if side not in ("home", "away"):
        raise TournamentError("اختر الفريق الفائز.")
    note = (note or "").strip()[:250]
    if not note:
        raise TournamentError("اكتب سبب الفوز الإداري.")
    with transaction.atomic():
        fixture = Fixture.objects.select_for_update(of=("self", "tournament")).select_related(
            "tournament", "home__team", "away__team").get(pk=fixture.pk)
        _require_live(fixture.tournament)
        if not fixture.ready:
            raise TournamentError("المباراة ما اكتمل طرفيها أو نتيجتها معتمدة.")
        fixture.walkover = True
        fixture.home_score = fixture.away_score = fixture.home_penalties = fixture.away_penalties = None
        fixture.note = note
        fixture.mvp = None
        fixture.save(update_fields=["walkover", "home_score", "away_score", "home_penalties", "away_penalties", "note", "mvp"])
        fixture.events.all().delete()
        fixture.appearances.all().delete()
        _confirm(fixture, by, winner=fixture.home if side == "home" else fixture.away)
        log(fixture.tournament, "walkover", by, f"{fixture}: {note}", fixture=fixture.pk, side=side)
    after_commit(lambda: notices.result_confirmed(fixture))
    after_commit(lambda: _award_achievements(fixture))
    return fixture


def _award_achievements(fixture):
    """After a confirmed result: the players of that game (and everyone in a tournament that just finished) get any
    achievement it unlocked: first win, goals, hat-trick, champion, runner-up, top scorer."""
    from accounts.models import User
    from player.achievements import sync_safely

    if fixture.tournament.status == Status.FINISHED:
        ids = Appearance.objects.filter(fixture__tournament=fixture.tournament).values("player_id")
        ids = set(ids.values_list("player_id", flat=True)) | set(_team_members_ids(fixture.home, fixture.away))
    else:
        ids = set(Appearance.objects.filter(fixture=fixture).values_list("player_id", flat=True))
    sync_safely(User.objects.filter(pk__in=ids))


def _team_members_ids(*entries):
    from teams.models import Membership

    return Membership.objects.filter(team_id__in=[e.team_id for e in entries if e]).values_list("player_id", flat=True)


def _winner_of(fixture):
    if fixture.home_score != fixture.away_score:
        return fixture.home if fixture.home_score > fixture.away_score else fixture.away
    return fixture.home if fixture.home_penalties > fixture.away_penalties else fixture.away


def _confirm(fixture, by, winner=None):
    """Inside a transaction, with the fixture locked."""
    fixture.winner = winner or _winner_of(fixture)
    fixture.status = FStatus.COMPLETED
    fixture.confirmed_by = by
    fixture.confirmed_at = timezone.now()
    fixture.save(update_fields=["winner", "status", "confirmed_by", "confirmed_at"])
    tournament = _lock(fixture.tournament)
    fixture.tournament = tournament
    if tournament.status == Status.UPCOMING:
        tournament.status = Status.ONGOING
        tournament.save(update_fields=["status"])
    log(tournament, "result_confirmed", by, f"{fixture} → {fixture.winner}", fixture=fixture.pk, winner=fixture.winner_id)
    _advance(fixture)


def _advance(fixture):
    """Put the fixture's winner into its place in the next round, or crown the champion after the final."""
    tournament = fixture.tournament
    if fixture.round == tournament.rounds:
        tournament.champion = fixture.winner
        tournament.status = Status.FINISHED
        if not tournament.ends_on:
            tournament.ends_on = timezone.localdate()
        tournament.save(update_fields=["champion", "status", "ends_on"])
        return
    nxt = Fixture.objects.select_for_update().get(tournament=tournament, round=fixture.round + 1, slot=fixture.slot // 2)
    if nxt.is_confirmed:
        raise TournamentError("مباراة الدور اللي بعده معتمدة، ما يتغير طرفها.")
    field = "home" if fixture.slot % 2 == 0 else "away"
    other = nxt.away_id if field == "home" else nxt.home_id
    if other is not None and other == fixture.winner_id:
        raise TournamentError("نفس الفريق ما يتأهل مرتين لنفس المباراة.")
    setattr(nxt, field, fixture.winner)
    nxt.save(update_fields=[field])


def reopen_result(fixture, *, by):
    """Undo a confirmed result to correct it, as long as the next game hasn't been played."""
    _require_organizer(fixture.tournament, by, "تعديل النتائج للمنظم بس.")
    with transaction.atomic():
        fixture = Fixture.objects.select_for_update().select_related("tournament").get(pk=fixture.pk)
        tournament = _lock(fixture.tournament)
        if not fixture.is_confirmed or fixture.is_bye:
            raise TournamentError("ما فيه نتيجة معتمدة تنفتح.")
        if tournament.status == Status.CANCELLED:
            raise TournamentError("البطولة ملغية.")
        if fixture.round < tournament.rounds:
            nxt = Fixture.objects.select_for_update().get(tournament=tournament, round=fixture.round + 1, slot=fixture.slot // 2)
            if nxt.is_confirmed or nxt.has_draft_result:
                raise TournamentError("مباراة الدور اللي بعدها لها نتيجة. افتحها أول.")
            field = "home" if fixture.slot % 2 == 0 else "away"
            setattr(nxt, field, None)
            nxt.save(update_fields=[field])
        else:
            tournament.champion = None
            tournament.status = Status.ONGOING
            tournament.save(update_fields=["champion", "status"])
        old_winner = fixture.winner_id
        fixture.winner = None
        fixture.status = FStatus.SCHEDULED
        fixture.confirmed_at = None
        fixture.confirmed_by = None
        if fixture.walkover:
            fixture.walkover = False
        fixture.save(update_fields=["winner", "status", "confirmed_at", "confirmed_by", "walkover"])
        log(tournament, "result_reopened", by, str(fixture), fixture=fixture.pk, previous_winner=old_winner)
    return fixture


# ---- reading ----

def bracket(tournament):
    fixtures = list(tournament.fixtures.select_related("home__team", "away__team", "winner"))
    return [{"number": n, "name": tournament.round_name(n), "fixtures": [f for f in fixtures if f.round == n]}
            for n in range(1, tournament.rounds + 1)]


def team_history(team):
    return (
        Fixture.objects.filter(status=FStatus.COMPLETED, is_bye=False)
        .filter(Q(home__team=team) | Q(away__team=team))
        .select_related("tournament", "home__team", "away__team", "winner")
        .order_by("-tournament__starts_on", "-round")
    )


def upcoming_for_team(team):
    return (Fixture.objects.filter(Q(home__team=team) | Q(away__team=team), tournament__status__in=[Status.UPCOMING, Status.ONGOING])
            .exclude(status=FStatus.COMPLETED).filter(home__isnull=False, away__isnull=False)
            .select_related("tournament", "home__team", "away__team", "stadium").order_by("scheduled_at", "round"))


# ---- scheduled jobs ----

def run_scheduled(now=None):
    """Close registrations whose last day passed, warn organizers a day before, and remind teams before games."""
    from notifications.routing import _remind_hours

    now = now or timezone.now()
    today = timezone.localdate(now)
    closed = 0
    for tournament in Tournament.objects.filter(status=Status.OPEN, registration_closes__lt=today):
        try:
            with transaction.atomic():
                close_registration(tournament)
            closed += 1
        except TournamentError:
            pass
    closing = 0
    for tournament in Tournament.objects.filter(status=Status.OPEN, registration_closes=today + timedelta(days=1)):
        closing += bool(notices.registration_closing(tournament))
    reminded = 0
    fixtures = list(Fixture.objects.filter(
        status=FStatus.SCHEDULED, tournament__status__in=[Status.UPCOMING, Status.ONGOING],
        home__isnull=False, away__isnull=False, scheduled_at__gt=now, scheduled_at__lte=now + timedelta(hours=24),
    ).select_related("tournament", "home__team", "away__team", "stadium"))
    for fixture in fixtures:
        players = _team_members(fixture.home.team) + _team_members(fixture.away.team)
        hours = _remind_hours({p.pk for p in players})
        for player in players:
            before = hours[player.pk]
            if before and fixture.scheduled_at - now <= timedelta(hours=before):
                reminded += bool(notices.fixture_reminder(fixture, player, now))
    return {"closed": closed, "closing": closing, "reminded": reminded}
