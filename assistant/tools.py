"""Read-only tools the assistant uses to answer from TAQSEEMA's own data. Each returns JSON-ready dicts.

The assistant never invents matches, prices or times: everything it says about them comes from here.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Avg, Count, F, Q
from django.utils import timezone
from django.utils.formats import date_format

from accounts.models import SAUDI_CITIES
from matches.models import Level, Match, Participant
from market.models import Category, Service
from stadiums.models import PitchSize, Stadium
from teams.models import Team
from tournaments.models import Tournament

MAX_ROWS = 8

SIZES = {label: value for value, label in PitchSize.choices}
LEVELS = {value: label for value, label in Level.choices}


def _money(value):
    return float(value) if isinstance(value, Decimal) else value


def _when(dt):
    local = timezone.localtime(dt)
    return {"date": local.date().isoformat(), "day": date_format(local, "l"), "time": local.strftime("%H:%M")}


def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ToolInputError(f"التاريخ '{value}' لازم يكون بصيغة YYYY-MM-DD.")


def _city(value):
    if not value:
        return None
    value = value.strip()
    if value in SAUDI_CITIES:
        return value
    match = next((c for c in SAUDI_CITIES if value in c or c in value), None)
    if match is None:
        raise ToolInputError(f"المدينة '{value}' مو من مدن تقسيمة. المدن: {'، '.join(SAUDI_CITIES)}")
    return match


class ToolInputError(ValueError):
    pass


# ---- Tools ----

def search_matches(user, city=None, district=None, date_from=None, date_to=None, level=None, pitch_size=None,
                   max_fee=None, min_spots=None):
    now = timezone.now()
    qs = Match.objects.upcoming(now).with_counts().select_related("stadium")
    if city:
        qs = qs.filter(stadium__city=_city(city))
    if district:
        qs = qs.filter(stadium__district__icontains=district.strip())
    start_day = _parse_date(date_from)
    end_day = _parse_date(date_to) or start_day
    tz = timezone.get_current_timezone()
    if start_day:
        qs = qs.filter(start__gte=datetime.combine(start_day, time.min, tz))
    if end_day:
        qs = qs.filter(start__lt=datetime.combine(end_day + timedelta(days=1), time.min, tz))
    if level:
        if level not in LEVELS:
            raise ToolInputError("المستوى لازم يكون beginner أو intermediate أو advanced.")
        qs = qs.filter(level__in=["any", level])
    if pitch_size:
        qs = qs.filter(stadium__size=pitch_size)
    if max_fee is not None:
        qs = qs.filter(fee__lte=max_fee)
    rows = []
    for match in qs.order_by("start")[:40]:
        if min_spots and match.spots_left < min_spots:
            continue
        rows.append({
            "id": match.pk, "title": match.display_title, "url": match.get_absolute_url(),
            "stadium": match.stadium.name, "city": match.stadium.city, "district": match.stadium.district,
            **_when(match.start), "level": LEVELS[match.level], "pitch": match.stadium.get_size_display(),
            "players_joined": match.joined_total, "capacity": match.capacity, "spots_left": match.spots_left,
            "fee_sar": _money(match.fee), "waiting_list": match.is_full,
        })
        if len(rows) == MAX_ROWS:
            break
    return {"count": len(rows), "matches": rows}


def search_stadiums(user, city=None, district=None, pitch_size=None, max_price_per_hour=None, date=None):
    qs = Stadium.objects.public()
    if city:
        qs = qs.filter(city=_city(city))
    if district:
        qs = qs.filter(district__icontains=district.strip())
    if pitch_size:
        qs = qs.filter(size=pitch_size)
    if max_price_per_hour is not None:
        qs = qs.filter(price_per_hour__lte=max_price_per_hour)
    qs = qs.annotate(rating=Avg("reviews__overall"), reviews_count=Count("reviews")).prefetch_related("working_hours")
    day = _parse_date(date)
    rows = []
    for stadium in qs.order_by("price_per_hour")[:MAX_ROWS]:
        row = {
            "id": stadium.pk, "name": stadium.name, "url": stadium.get_absolute_url(), "city": stadium.city,
            "district": stadium.district, "pitch": stadium.get_size_display(), "surface": stadium.get_surface_display(),
            "price_per_hour_sar": _money(stadium.price_per_hour), "amenities": stadium.amenities,
            "rating": round(stadium.rating, 1) if stadium.rating else None, "reviews": stadium.reviews_count,
        }
        if day:
            free = [s for s in stadium.slots_for(day) if s["available"]]
            row["free_slots_on_date"] = [timezone.localtime(s["start"]).strftime("%H:%M") for s in free][:12]
        rows.append(row)
    return {"count": len(rows), "stadiums": rows, "note": "تقسيمة فيها ملاعب كرة قدم بس."}


def stadium_free_slots(user, stadium_id, date):
    day = _parse_date(date)
    stadium = Stadium.objects.public().filter(pk=stadium_id).first()
    if stadium is None:
        raise ToolInputError("ما فيه ملعب معروض بهالرقم.")
    slots = [
        {"start": timezone.localtime(s["start"]).strftime("%H:%M"), "end": timezone.localtime(s["end"]).strftime("%H:%M"),
         "price_sar": _money(s["price"])}
        for s in stadium.slots_for(day) if s["available"]
    ]
    return {"stadium": stadium.name, "url": f"{stadium.get_absolute_url()}?date={day.isoformat()}", "date": day.isoformat(),
            "free_slots": slots}


def list_tournaments(user, city=None, open_only=True, pitch_size=None):
    qs = Tournament.objects.exclude(status=Tournament.Status.DRAFT).annotate(teams=Count("entries", filter=Q(entries__status="approved")))
    if open_only:
        qs = qs.filter(status=Tournament.Status.OPEN, registration_closes__gte=timezone.localdate())
    if city:
        qs = qs.filter(city=_city(city))
    if pitch_size:
        qs = qs.filter(size=pitch_size)
    return {"tournaments": [{
        "id": t.pk, "name": t.name, "url": t.get_absolute_url(), "city": t.city, "status": t.get_status_display(),
        "pitch": t.get_size_display(), "starts_on": t.starts_on.isoformat(), "registration_closes": t.registration_closes.isoformat(),
        "teams_registered": t.teams, "max_teams": t.max_teams, "min_players": t.min_players,
        "entry_fee_sar": _money(t.entry_fee), "prize": t.prize,
    } for t in qs.order_by("starts_on")[:MAX_ROWS]]}


def my_profile(user):
    from player.stats import summary

    profile = user.profile
    stats = summary(user)
    return {
        "name": user.get_full_name(), "city": profile.city, "position": profile.get_position_display(),
        "preferred_foot": profile.get_preferred_foot_display(), "self_level_1_to_5": profile.skill_level,
        "matches_played": stats["played"], "average_rating_from_players": stats["rating"],
        "ratings_count": stats["ratings_count"], "mvp_awards": stats["mvp"], "attendance_percent": stats["attendance"],
        "teams": stats["teams"],
        "recent_comments": list(user.ratings_received.exclude(comment="").values_list("comment", flat=True)[:5]),
        "recent_matches": [{
            "title": e.match.display_title, "stadium": e.match.stadium.name, **_when(e.match.start),
            "attended": not e.no_show, "url": e.match.get_absolute_url(),
        } for e in Participant.objects.filter(player=user, status=Participant.Status.JOINED, match__end__lt=timezone.now(),
                                              match__status=Match.Status.OPEN)
          .select_related("match__stadium").order_by("-match__start")[:5]],
    }


def my_schedule(user):
    from player.stats import upcoming

    return {"upcoming": [{
        "kind": "مباراة" if row["kind"] == "match" else "حجز ملعب", "title": row["title"], "place": str(row["place"]),
        **_when(row["start"]), "url": row["url"],
        "status": row["entry"].get_status_display() if row.get("entry") else row["booking"].state_label,
    } for row in upcoming(user, limit=10)]}


def my_teams(user):
    teams = Team.objects.filter(memberships__player=user).annotate(members=Count("memberships"))
    return {"teams": [{"id": t.pk, "name": t.name, "city": t.city, "members": t.members, "i_am_captain": t.captain_id == user.pk,
                       "url": t.get_absolute_url()} for t in teams]}


def search_services(user, category=None, city=None):
    qs = Service.objects.active().select_related("provider")
    if category:
        qs = qs.filter(category=category)
    if city:
        qs = qs.filter(city=_city(city))
    return {"services": [{
        "id": s.pk, "title": s.title, "category": s.get_category_display(), "city": s.city,
        "price_sar": _money(s.price), "price_label": s.price_label, "unit": s.get_unit_display(), "provider": str(s.provider), "url": s.get_absolute_url(),
    } for s in qs[:MAX_ROWS]]}


def match_details(user, match_id):
    match = Match.objects.with_counts().select_related("stadium", "organizer").filter(pk=match_id).first()
    if match is None:
        raise ToolInputError("ما فيه مباراة بهالرقم.")
    mine = match.participants.filter(player=user).exclude(status__in=["left", "removed"]).first()
    return {
        "id": match.pk, "title": match.display_title, "url": match.get_absolute_url(),
        "status": match.get_status_display(), "started_or_finished": match.has_started(timezone.now()),
        "stadium": match.stadium.name, "city": match.stadium.city, "district": match.stadium.district,
        **_when(match.start), "end_time": timezone.localtime(match.end).strftime("%H:%M"),
        "level": LEVELS[match.level], "pitch": match.stadium.get_size_display(),
        "players_joined": match.joined_total, "capacity": match.capacity, "spots_left": match.spots_left,
        "waiting_list": match.waiting_count if match.waiting_count is not None else match.waiting().count(),
        "fee_sar": _money(match.fee), "organizer": match.organizer.get_full_name() or match.organizer.username,
        "i_am_organizer": match.organizer_id == user.pk,
        "my_status": mine.get_status_display() if mine else "مو مسجّل",
        "teams_confirmed": match.participants.filter(status=Participant.Status.JOINED).exclude(side="").exists(),
    }


def team_details(user, team_id):
    team = Team.objects.filter(pk=team_id).select_related("captain").first()
    if team is None:
        raise ToolInputError("ما فيه فريق بهالرقم.")
    is_member = team.memberships.filter(player=user).exists()
    data = {
        "id": team.pk, "name": team.name, "city": team.city, "url": team.get_absolute_url(),
        "captain": team.captain.get_full_name() or team.captain.username, "members_count": team.memberships.count(),
        "open_to_join": team.is_open, "i_am_member": is_member,
        "tournaments": [{"name": e.tournament.name, "status": e.tournament.get_status_display(),
                         "starts_on": e.tournament.starts_on.isoformat(), "url": e.tournament.get_absolute_url()}
                        for e in team.tournament_entries.filter(status="approved").select_related("tournament").order_by("-tournament__starts_on")[:5]],
    }
    if is_member:  # member names are only shown to the team itself
        data["members"] = [{"name": m.player.get_full_name() or m.player.username,
                            "position": m.player.profile.get_position_display() if hasattr(m.player, "profile") else ""}
                           for m in team.memberships.select_related("player__profile")]
        data["upcoming_team_matches"] = [{
            "title": m.display_title, "stadium": m.stadium.name, **_when(m.start), "url": m.get_absolute_url(),
        } for m in Match.objects.upcoming().filter(team=team).select_related("stadium").order_by("start")[:5]]
    return data


def my_tournaments(user):
    """The organizer's own tournaments with what's waiting on them."""
    from professionals.models import ProRequest
    from tournaments.models import Entry, Fixture

    now = timezone.now()
    rows = (Tournament.objects.filter(organizer=user)
            .annotate(approved=Count("entries", filter=Q(entries__status=Entry.Status.APPROVED), distinct=True),
                      pending=Count("entries", filter=Q(entries__status=Entry.Status.PENDING), distinct=True))
            .order_by("-starts_on")[:12])
    out = []
    for t in rows:
        games = t.fixtures.filter(home__isnull=False, away__isnull=False, is_bye=False)
        out.append({
            "id": t.pk, "name": t.name, "status": t.get_status_display(), "city": t.city, "url": t.get_absolute_url(),
            "manage_url": f"/tournaments/{t.pk}/manage/", "crew_url": f"/tournaments/{t.pk}/crew/",
            "starts_on": t.starts_on.isoformat(), "registration_closes": t.registration_closes.isoformat(),
            "teams_approved": t.approved, "registration_requests_waiting": t.pending,
            "min_teams": t.min_teams, "max_teams": t.max_teams, "draw_done": bool(t.bracket_size),
            "games_waiting_for_result": games.exclude(status=Fixture.Status.COMPLETED).filter(scheduled_at__lt=now).count(),
            "games_without_time": games.filter(status=Fixture.Status.SCHEDULED, scheduled_at__isnull=True).count(),
            "crew_confirmed": ProRequest.objects.filter(tournament=t, status__in=("accepted", "completed")).count(),
            "crew_requests_waiting": ProRequest.objects.filter(tournament=t, status="pending").count(),
        })
    return {"tournaments": out}


def tournament_overview(user, tournament_id):
    """One of the organizer's tournaments in detail: teams, requests, next games, crew."""
    from professionals.models import ProRequest
    from tournaments.models import Entry, Fixture

    t = Tournament.objects.filter(pk=tournament_id, organizer=user).first()
    if t is None:
        raise ToolInputError("ما لقيت بطولة بهالرقم من بطولاتك.")
    now = timezone.now()
    games = t.fixtures.filter(home__isnull=False, away__isnull=False, is_bye=False).select_related("home__team", "away__team", "winner__team")
    return {
        "id": t.pk, "name": t.name, "status": t.get_status_display(), "url": t.get_absolute_url(),
        "manage_url": f"/tournaments/{t.pk}/manage/", "crew_url": f"/tournaments/{t.pk}/crew/",
        "city": t.city, "stadium": t.stadium.name if t.stadium else "", "pitch": t.get_size_display(),
        "starts_on": t.starts_on.isoformat(), "registration_closes": t.registration_closes.isoformat(),
        "requires_approval": t.requires_approval, "min_teams": t.min_teams, "max_teams": t.max_teams,
        "min_players": t.min_players, "entry_fee_sar": _money(t.entry_fee), "prize": t.prize,
        "draw_done": bool(t.bracket_size), "current_round": t.round_name(t.current_round) if t.bracket_size and t.current_round else "",
        "teams_approved": [e.team.name for e in t.entries.filter(status=Entry.Status.APPROVED).select_related("team")],
        "registration_requests_waiting": [e.team.name for e in t.entries.filter(status=Entry.Status.PENDING).select_related("team")],
        "games_waiting_for_result": [{"game": f"{f.home.team} × {f.away.team}", **_when(f.scheduled_at), "url": f.get_absolute_url()}
                                     for f in games.exclude(status=Fixture.Status.COMPLETED).filter(scheduled_at__lt=now)[:8]],
        "next_games": [{"game": f"{f.home.team} × {f.away.team}", **_when(f.scheduled_at), "url": f.get_absolute_url()}
                       for f in games.filter(status=Fixture.Status.SCHEDULED, scheduled_at__gte=now).order_by("scheduled_at")[:6]],
        "games_without_time": games.filter(status=Fixture.Status.SCHEDULED, scheduled_at__isnull=True).count(),
        "crew": [{"name": r.profile.display_name, "role": r.get_service_type_display(), "status": r.get_status_display(),
                  "rated": hasattr(r, "review")}
                 for r in ProRequest.objects.filter(tournament=t).exclude(status__in=("declined", "cancelled")).select_related("profile", "review")],
    }


def search_crew(user, kind, city=None):
    """Referees, commentators or photographers: published crew profiles (best rated first), then matching services
    offered in the sports market."""
    from professionals.models import Kind, ProfessionalProfile

    if kind not in Kind.values:
        raise ToolInputError("النوع لازم يكون referee أو commentator أو photographer.")
    qs = (ProfessionalProfile.objects.published().filter(kind=kind)
          .annotate(score=Avg("reviews__rating", filter=Q(reviews__is_hidden=False)),
                    jobs=Count("reviews", filter=Q(reviews__is_hidden=False), distinct=True)))
    if city:
        city = _city(city)
        qs = qs.filter(Q(city=city) | Q(service_cities__icontains=city))
    crew = [{
        "source": "طاقم المباريات", "name": p.display_name, "kind": p.get_kind_display(), "icon": p.icon,
        "avatar": p.avatar.url if p.avatar else "", "city": p.city, "years_experience": p.years_experience,
        "availability": p.get_availability_display(), "rating": round(p.score, 1) if p.score else None, "rated_jobs": p.jobs,
        "price_from_sar": _money(p.price_from) if p.price_from is not None else None, "price_unit": "",
        "verified": p.verification == "verified", "url": p.get_absolute_url(),
    } for p in qs.order_by(F("score").desc(nulls_last=True), "-jobs", "display_name")[:MAX_ROWS]]
    services = Service.objects.active().filter(category=kind).exclude(provider=user).select_related("provider__profile")
    if city:
        services = services.filter(city=city)
    crew += [{
        "source": "السوق الرياضي", "name": s.title, "provider": s.provider.get_full_name() or s.provider.username,
        "kind": s.get_category_display(), "icon": s.icon,
        "avatar": s.image.url if s.image else (s.provider.profile.avatar.url if s.provider.profile.avatar else ""),
        "city": s.city, "years_experience": None, "availability": "", "rating": None, "rated_jobs": 0,
        "price_from_sar": _money(s.price), "price_label": s.price_label, "price_unit": s.get_unit_display(), "verified": False, "url": s.get_absolute_url(),
    } for s in services[:MAX_ROWS - min(len(crew), MAX_ROWS // 2)]]
    return {"crew": crew}


def platform_help(user, topic):
    """Fixed facts about how TAQSEEMA works. Written from the real rules in the code, not generated."""
    cancel = settings.BOOKING_CANCEL_HOURS
    topics = {
        "booking": [
            "تحجز من صفحة الملعب: تختار اليوم ثم الوقت الفاضي وتأكد الحجز.",
            "الحجز يوصل لمالك الملعب ويأكده، وتوصلك إشعار بحالته.",
            "تقدر تشوف حجوزاتك من لوحة اللاعب.",
        ],
        "cancellation": [
            f"إلغاء حجز الملعب مسموح قبل الموعد بعدد ساعات يحدده كل ملعب (الافتراضي {cancel} ساعات). بعدها تواصل مع الملعب.",
            "لو انلغى الحجز تنلغي المباراة المفتوحة عليه ويوصل إشعار للاعبين.",
            "المنظم يقدر يلغي مباراته، وبعدها يقدر يفتحها من جديد من صفحة الحجز.",
        ],
        "joining": [
            "تنضم لمباراة من صفحتها بزر الانضمام. لو كانت مكتملة تدخل قائمة الانتظار وتنضم تلقائيًا أول ما يفضى مكان.",
            "ما تقدر تنضم لمباراتين بنفس الوقت، ولا بعد ما تبدأ المباراة.",
            "تقدر تنسحب قبل بداية المباراة. المنظم ما ينسحب، يلغي المباراة بدال كذا.",
            "رمز الحضور (QR) في صفحة المباراة، توريه للمنظم أول ما توصل.",
        ],
        "ratings": [
            "التقييم يفتح بعد نهاية المباراة ويقفل بعد يومين.",
            "تقيّم بس اللاعبين اللي لعبت معهم، من ١ إلى ٥، ومرة وحدة لكل لاعب في المباراة.",
            "تقدر تصوّت لأفضل لاعب (MVP) في نفس الفترة.",
        ],
        "tournaments": [
            "تسجيل الفريق في البطولة يكون من قائد الفريق، والتسجيل مفتوح لين تاريخ إغلاق التسجيل.",
            "لازم يكون في الفريق الحد الأدنى من اللاعبين اللي تحدده البطولة، وما يتجاوز عدد الفرق الحد الأعلى.",
            "بعض البطولات تحتاج موافقة المنظم على التسجيل، والقائد يوصله إشعار بالقبول أو الرفض.",
            "اللاعب يلعب مع فريق واحد بس في البطولة، والفريق يقدر ينسحب لين تنزل القرعة.",
            "نظام البطولة خروج المغلوب. لو عدد الفرق مو ٤ أو ٨ أو ١٦ أو ٣٢، أعلى الفرق تصنيفًا تتأهل مباشرة للدور الثاني.",
            "الفائز يتأهل بعد ما يعتمد المنظم النتيجة، ولو تعادلوا تنحسم بركلات الترجيح.",
        ],
        "organizing": [
            "البطولة تبدأ مسودة. تفتح التسجيل من «لوحة المنظم»، ويقفل تلقائي بعد آخر يوم للتسجيل أو تقفله بنفسك.",
            "لو فعّلت «التسجيل يحتاج موافقتي» تقبل أو ترفض طلبات الفرق من لوحة المنظم، والقائد يوصله إشعار.",
            "بعد قفل التسجيل تعرض القرعة وتعتمدها، وبعدها تحدد مواعيد المباريات وتسجّل النتائج وتعتمدها.",
            "الفائز ما يتأهل إلا بعد ما تعتمد النتيجة. تقدر تعطي فوز إداري، أو ترجع تفتح نتيجة اعتمدتها لو فيها غلط.",
            "تقدر تلغي البطولة بسبب واضح، ويوصل إشعار للفرق المسجلة.",
        ],
        "crew": [
            "تضيف حكام ومعلقين ومصورين لبطولتك من تبويب «طاقم البطولة» في صفحة البطولة.",
            "يوصلهم طلب، وما ينضمون للطاقم إلا بعد ما يقبلون. وسائل التواصل تنفتح للطرفين بعد القبول.",
            "بعد ما يخلص الشغل تأكد إنه تم من صفحة الطلب، وبعدها تقيّمه من ١ إلى ٥ مرة وحدة.",
            "الطاقم المؤكد يطلع للناس في صفحة البطولة.",
        ],
        "listings": [
            "تعرض خدمتك من «اعرض خدمة»: تختار النوع والمدينة والمدن اللي تغطيها، وطريقة التسعير: سعر ثابت، أو يبدأ من، أو حسب الطلب.",
            "الخدمة تنحفظ مسودة أو تنشرها على طول. تقدر توقفها مؤقتًا أو تأرشفها من صفحة إدارتها، والموقفة ما تطلع للعملاء.",
            "من صفحة إدارة الخدمة تضيف لين ٨ صور من أعمالك، وإضافات بسعر أو حسب الطلب.",
            "تحدد أيام شغلك في الخدمة، وتقفل أيام معينة من لوحتك فما يوصلك عليها طلبات.",
            "لو عندك ملف في طاقم المباريات (حكم، معلق، مصور) تنربط خدمتك فيه وتطلع أعمالك وشاراتك للعميل.",
        ],
        "requests": [
            "لما يوصلك طلب: تقبله بالسعر المعروض، أو ترسل عرض سعر (وتقدر تقترح يوم ثاني)، أو تعتذر.",
            "قبولك ما يثبت الحجز: الحجز يتأكد بعد ما يأكده العميل أو يقبل عرضك.",
            "ما يوصلك طلبين بنفس الوقت للحكام والمعلقين والمصورين: تقسيمة يمنع التعارض مع حجوزاتك المؤكدة.",
            "يوم الشغل تضغط «بدأت الشغل»، وبعد الموعد «خلص الشغل»، وبعدها يقدر العميل يقيّمك.",
            f"العميل يقدر يلغي الحجز المؤكد قبل الموعد بـ{settings.MARKET_CANCEL_HOURS} ساعة، وأنت تقدر تلغي مع ذكر السبب.",
            "تقسيمة ما يستلم مدفوعات: الدفع تتفقون عليه بينكم بعد تأكيد الحجز، ووسائل التواصل تنفتح بعد التأكيد.",
            "طلبات تصميم الأطقم يجي معها تصميم العميل؛ تقدر تطلب تعديل عليه قبل ما ترسل عرضك.",
        ],
        "reviews": [
            "العميل يقيّمك بس بعد ما تكتمل الخدمة، مرة وحدة لكل طلب: تقييم عام، والجودة، والالتزام، والتواصل.",
            "تقدر ترد على أي تقييم من صفحة الطلب، والرد يطلع للناس تحت التقييم.",
            "لو التقييم فيه إساءة أو مو صحيح تقدر تبلّغ عنه، والإدارة تراجعه.",
        ],
        "teams": [
            "تقدر تسوي فريق وتصير قائده، والفريق ممكن يكون مفتوح لأي لاعب أو بالدعوة بس.",
            "في الفريق قائد واحد، ويقدر يعيّن نواب قائد يدعون لاعبين ويشيلون اللاعبين. القائد ما يطلع إلا بعد ما يسلّم القيادة.",
            "المنظم يوزع لاعبي المباراة على فرق متوازنة من صفحة «وزّع الفرق»، والتوزيع ما يطلع للاعبين إلا بعد ما يعتمده.",
        ],
    }
    allowed = _help_topics(user)
    if topic not in topics or topic not in allowed:
        raise ToolInputError(f"المواضيع المتاحة: {'، '.join(allowed)}")
    return {"topic": topic, "facts": topics[topic]}


# ---- Service providers ----

def _provider_actions(user, item):
    from market.services import actions

    return [label for _, label in actions(user, item)]


def my_listings(user):
    """The provider's own listings: status, price, rating and the requests open on each."""
    from market import services as market

    out = []
    for s in user.services.annotate(open_requests=Count("requests", filter=Q(requests__status__in=("pending", "quoted", "accepted",
                                                                                                 "confirmed", "in_progress")))
                                    ).order_by("status", "-updated_at")[:12]:
        avg, count = market.rating_for(service=s)
        out.append({
            "id": s.pk, "title": s.title, "category": s.get_category_display(), "status": s.get_status_display(),
            "price": s.price_label, "price_sar": _money(s.price), "city": s.city, "cities_served": s.area_list,
            "working_days": s.available_days_display() or "كل الأيام", "rating": avg, "reviews": count,
            "open_requests": s.open_requests, "gallery_images": s.images.count(), "url": s.get_absolute_url(),
            "manage_url": f"/market/mine/{s.pk}/",
        })
    return {"listings": out, "new_listing_url": "/market/mine/new/"}


def my_requests(user, show="waiting"):
    """Requests on the provider's listings. waiting = needs their reply, upcoming = booked, history = finished."""
    from market.models import ServiceRequest
    from professionals.models import ProRequest

    groups = {
        "waiting": ("pending", "quoted"),
        "upcoming": ("accepted", "confirmed", "in_progress"),
        "history": ("completed", "declined", "cancelled"),
    }
    if show not in groups:
        raise ToolInputError("show لازم يكون waiting أو upcoming أو history.")
    items = (ServiceRequest.objects.filter(service__provider=user, status__in=groups[show])
             .select_related("service", "requester", "tournament", "match"))
    items = items.order_by("-needed_on") if show == "history" else items.order_by("needed_on", "start_time")
    rows = [{
        "id": r.pk, "service": r.service.title, "customer": r.requester.first_name or r.requester.username,
        "date": r.needed_on.isoformat(), "time": r.start_time.strftime("%H:%M") if r.start_time else "",
        "location": r.location, "status": r.get_status_display(),
        "price_sar": _money(r.price_for_display), "price_is_agreed": r.agreed_price is not None,
        "for_tournament": str(r.tournament) if r.tournament else "", "has_design": bool(r.design_snapshot),
        "you_can": _provider_actions(user, r), "url": r.get_absolute_url(),
    } for r in items[:MAX_ROWS]]
    crew = {"waiting": ("pending",), "upcoming": ("accepted",), "history": ("completed", "declined", "cancelled")}[show]
    jobs = (ProRequest.objects.filter(profile__user=user, status__in=crew).select_related("profile", "requester", "tournament")
            .order_by("starts_at")[:MAX_ROWS])
    return {
        "show": show, "market_requests": rows, "total": items.count(),
        "crew_requests": [{"role": j.get_service_type_display(), "from": j.requester.first_name or j.requester.username,
                           **_when(j.starts_at), "status": j.get_status_display(),
                           "for_tournament": str(j.tournament) if j.tournament else "", "url": j.get_absolute_url()}
                          for j in jobs],
        "all_requests_url": "/market/mine/incoming/",
    }


def my_reviews(user):
    """What customers said about the provider, from completed services only."""
    from market import services as market
    from market.models import ServiceReview

    avg, count = market.rating_for(provider=user)
    reviews = ServiceReview.objects.filter(provider=user, is_hidden=False).select_related("service", "request")
    detail = reviews.aggregate(quality=Avg("quality"), punctuality=Avg("punctuality"), communication=Avg("communication"))
    return {
        "average_rating": avg, "reviews": count, "completed_services": market.completed_count(user),
        "averages": {k: round(v, 1) if v else None for k, v in detail.items()},
        "recent": [{"rating": r.rating, "comment": r.comment, "service": r.service.title, "date": r.created_at.date().isoformat(),
                    "you_replied": bool(r.response), "url": r.request.get_absolute_url()} for r in reviews[:6]],
    }


def market_prices(user, category, city=None):
    """Prices other providers ask for the same kind of service, from published listings only."""
    from statistics import median

    if category not in Category.values:
        raise ToolInputError(f"category لازم يكون واحد من: {'، '.join(Category.values)}")
    qs = Service.objects.active().filter(category=category).exclude(provider=user).select_related("provider", "pro_profile")
    if city:
        city = _city(city)
        qs = qs.filter(Q(city=city) | Q(service_area__icontains=city))
    listings = list(qs)
    priced = [s.price for s in listings if s.price is not None]
    return {
        "category": Category(category).label, "city": city or "كل المدن", "listings_found": len(listings),
        "with_a_price": len(priced), "quote_only": len(listings) - len(priced),
        "lowest_sar": _money(min(priced)) if priced else None, "highest_sar": _money(max(priced)) if priced else None,
        "median_sar": _money(median(priced)) if priced else None,
        "examples": [{"title": s.title, "provider": s.pro_profile.display_name if s.pro_profile else (s.provider.get_full_name() or s.provider.username),
                      "price": s.price_label, "city": s.city, "url": s.get_absolute_url()} for s in listings[:MAX_ROWS]],
    }


# ---- Definitions sent to the model ----

_date = {"type": "string", "description": "YYYY-MM-DD"}
_city_prop = {"type": "string", "description": "اسم المدينة بالعربي، مثل الرياض"}
_size = {"type": "string", "enum": [v for v, _ in PitchSize.choices], "description": "5=خماسي 6=سداسي 7=سباعي 8=ثماني 11=ملعب كامل"}

TOOLS = [
    {
        "name": "search_matches",
        "description": "Search open football matches players can join on TAQSEEMA (upcoming only). Returns time, place, "
                       "level, spots left, fee and the match page URL. Use for any question about matches to play.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {
            "city": _city_prop, "district": {"type": "string"}, "date_from": _date,
            "date_to": {**_date, "description": "YYYY-MM-DD, inclusive. Omit for a single day (= date_from)."},
            "level": {"type": "string", "enum": ["beginner", "intermediate", "advanced"]}, "pitch_size": _size,
            "max_fee": {"type": "number", "description": "Highest fee per player in SAR"},
            "min_spots": {"type": "integer", "description": "Need at least this many free spots"},
        }},
    },
    {
        "name": "search_stadiums",
        "description": "Search football stadiums to book. Give a date to also get that day's free start times. "
                       "TAQSEEMA has football pitches only (no padel, basketball, etc.).",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {
            "city": _city_prop, "district": {"type": "string"}, "pitch_size": _size,
            "max_price_per_hour": {"type": "number"}, "date": _date,
        }},
    },
    {
        "name": "stadium_free_slots",
        "description": "Free booking slots with prices for one stadium on one date.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["stadium_id", "date"],
                         "properties": {"stadium_id": {"type": "integer"}, "date": _date}},
    },
    {
        "name": "list_tournaments",
        "description": "Tournaments on TAQSEEMA. By default only those open for registration.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {
            "city": _city_prop, "open_only": {"type": "boolean"}, "pitch_size": _size,
        }},
    },
    {
        "name": "my_profile",
        "description": "The signed-in player's own profile and stats: position, level, matches played, average rating "
                       "from other players, MVP awards, attendance and recent comments. Use for advice about improving.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "my_schedule",
        "description": "The signed-in player's upcoming matches and stadium bookings.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "my_teams",
        "description": "Teams the signed-in player belongs to, with member counts.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "search_services",
        "description": "Sports services in the marketplace: photographers, referees, commentators, kit designers.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {
            "category": {"type": "string", "enum": [v for v, _ in Category.choices]}, "city": _city_prop,
        }},
    },
    {
        "name": "match_details",
        "description": "Full details of one match by id: time, place, players joined, spots, waiting list, fee, "
                       "organizer, and the signed-in player's own status in it.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["match_id"],
                         "properties": {"match_id": {"type": "integer"}}},
    },
    {
        "name": "team_details",
        "description": "One team by id: captain, member count, tournaments. If the signed-in player is a member, also "
                       "the member list and the team's upcoming matches.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["team_id"],
                         "properties": {"team_id": {"type": "integer"}}},
    },
    {
        "name": "platform_help",
        "description": "Official rules of TAQSEEMA for a topic. Use for any 'how do I / can I / what is the rule' question "
                       "about booking, cancellation, joining matches, ratings, tournaments or teams.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["topic"], "properties": {
            "topic": {"type": "string", "enum": ["booking", "cancellation", "joining", "ratings", "tournaments", "teams"]},
        }},
    },
]

ORGANIZER_TOOL_DEFS = [
    {
        "name": "my_tournaments",
        "description": "The signed-in organizer's own tournaments: status, dates, approved teams, registration requests "
                       "waiting, games waiting for a result or a time, and crew counts. Use first for any question about "
                       "'my tournaments' or what needs doing.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "tournament_overview",
        "description": "One of the organizer's own tournaments by id: teams, waiting requests, games waiting for results, "
                       "next games and the crew (referees, commentators, photographers) with their status.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["tournament_id"],
                         "properties": {"tournament_id": {"type": "integer"}}},
    },
    {
        "name": "search_crew",
        "description": "Find referees, commentators or photographers on TAQSEEMA for a tournament: crew profiles "
                       "(rating, experience, availability, starting price) and services offered in the sports market "
                       "(price and unit). Each row's 'source' says which.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["kind"], "properties": {
            "kind": {"type": "string", "enum": ["referee", "commentator", "photographer"]}, "city": _city_prop,
        }},
    },
    {
        "name": "platform_help",
        "description": "Official rules of TAQSEEMA for an organizer. Use for any 'how do I / can I' question about running "
                       "a tournament, the tournament crew or teams.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["topic"], "properties": {
            "topic": {"type": "string", "enum": ["organizing", "crew", "tournaments", "teams"]},
        }},
    },
]
PROVIDER_TOOLS = [
    {
        "name": "my_listings",
        "description": "The signed-in provider's own marketplace listings: status (published, draft, paused, archived), "
                       "price, cities, working days, rating and open requests on each. Use for 'my services' questions.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "my_requests",
        "description": "Requests on the provider's listings, plus crew requests on their crew profile. show=waiting: needs "
                       "their reply (new requests and quotes waiting for the customer); upcoming: accepted or confirmed "
                       "bookings; history: completed, declined or cancelled. Each row lists what the provider can do now.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {
            "show": {"type": "string", "enum": ["waiting", "upcoming", "history"]},
        }},
    },
    {
        "name": "my_reviews",
        "description": "The provider's customer reviews: average rating, quality/punctuality/communication averages, recent "
                       "comments and whether they replied.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "market_prices",
        "description": "What other providers ask for the same kind of service on TAQSEEMA (published listings only): lowest, "
                       "median and highest price and examples. Use when the provider asks how to price a service.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["category"], "properties": {
            "category": {"type": "string", "enum": [v for v, _ in Category.choices],
                         "description": "photographer=مصور، commentator=معلق، referee=حكم، kit_designer=مصمم أطقم، other=خدمات أخرى"},
            "city": _city_prop,
        }},
    },
    {
        "name": "platform_help",
        "description": "Official rules of TAQSEEMA for a service provider. Use for any 'how do I / can I' question about "
                       "listing a service, handling requests, quotes, cancellation, payment or reviews.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["topic"], "properties": {
            "topic": {"type": "string", "enum": ["listings", "requests", "reviews"]},
        }},
    },
]

# Organizers don't book stadiums, so the stadium tools stay with players.
_SHARED_FOR_ORGANIZER = ("list_tournaments", "team_details")
ORGANIZER_TOOLS = [t for t in TOOLS if t["name"] in _SHARED_FOR_ORGANIZER] + ORGANIZER_TOOL_DEFS
# Players keep their own help topics; the organizer-only ones are added to the organizer's schema above.

FUNCTIONS = {
    "search_matches": search_matches, "search_stadiums": search_stadiums, "stadium_free_slots": stadium_free_slots,
    "list_tournaments": list_tournaments, "my_profile": my_profile, "my_schedule": my_schedule, "my_teams": my_teams,
    "search_services": search_services, "match_details": match_details, "team_details": team_details,
    "platform_help": platform_help,
    "my_tournaments": my_tournaments, "tournament_overview": tournament_overview, "search_crew": search_crew,
    "my_listings": my_listings, "my_requests": my_requests, "my_reviews": my_reviews, "market_prices": market_prices,
}


# Tools whose rows are also shown as clickable cards under the answer: tool name -> key of the list in its result.
CARD_TOOLS = {"search_crew": "crew"}
MAX_CARDS = 8


def cards_from(name, text):
    """The card rows from one successful tool result (JSON text), or []."""
    import json

    key = CARD_TOOLS.get(name)
    if not key:
        return []
    try:
        rows = json.loads(text).get(key) or []
    except (ValueError, AttributeError):
        return []
    fields = ("source", "name", "provider", "kind", "icon", "avatar", "city", "years_experience", "availability", "rating",
              "rated_jobs", "price_from_sar", "price_unit", "verified", "url")
    return [{f: row.get(f) for f in fields} for row in rows if isinstance(row, dict) and str(row.get("url", "")).startswith("/")]


def audience(user):
    """Which assistant this account gets: organizers and service providers each have their own."""
    if getattr(user, "is_organizer", False):
        return "organizer"
    if getattr(user, "is_provider", False):
        return "provider"
    return "player"


def _help_topics(user):
    """The help topics this account's assistant offers (from its own platform_help schema)."""
    for tool in tools_for(user):
        if tool["name"] == "platform_help":
            return tool["input_schema"]["properties"]["topic"]["enum"]
    return []


def tools_for(user):
    """Organizers get their tournaments and crew; providers their listings and requests; players matches and stats."""
    return {"organizer": ORGANIZER_TOOLS, "provider": PROVIDER_TOOLS}.get(audience(user), TOOLS)


def _allowed(user):
    return {tool["name"]: set(tool["input_schema"]["properties"]) for tool in tools_for(user)}


def run(user, name, arguments):
    """Run one tool call. Returns (json_text, is_error)."""
    import json

    allowed = _allowed(user)
    if name not in FUNCTIONS or name not in allowed:
        return f"Unknown tool {name}", True
    if not isinstance(arguments, dict) or set(arguments) - allowed[name]:
        return f"Invalid arguments for {name}: {arguments}", True
    try:
        result = FUNCTIONS[name](user, **arguments)
    except (ToolInputError, TypeError, ValueError) as error:
        return str(error), True
    return json.dumps(result, ensure_ascii=False, default=str), False
