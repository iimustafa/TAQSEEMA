"""A busy demo across Saudi Arabia's main cities (used by `manage.py seed_demo`).

Players, teams, stadiums with photos, played matches with ratings and MVP votes, upcoming and live open matches,
tournaments (finished, ongoing and open for registration), stadium reviews and a kit for every team.

Every account made here is a demo account: username ``demo_lg_…``, email ``…@taqseema.test`` and no usable
password. Names are male, as the demo data rules ask. Built on the models directly so no email, SMS or push is sent.
Running it again changes nothing once the league exists (it only refreshes the demo stadium photos).
"""
import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from accounts.models import Profile, User
from bookings.models import Booking, Review
from kits import catalog as kit_catalog
from kits.models import JerseyDesign
from matches.models import Level, Match
from stadiums.demo import SAUDI_PHOTOS, set_demo_cover
from stadiums.models import PitchSize, Stadium, Surface, WorkingHours, create_default_hours
from teams.models import Membership, Team
from tournaments.models import Entry, Fixture, Tournament
from tournaments.rules import DEFAULT_RULES

from .demo import _after_match, _match_from

# City, a short code for usernames, and two districts that get a stadium each.
CITIES = [
    ("الرياض", "ruh", ("الياسمين", "العقيق")),
    ("جدة", "jed", ("الروضة", "السلامة")),
    ("مكة المكرمة", "mkh", ("العوالي", "الشرائع")),
    ("المدينة المنورة", "med", ("العزيزية", "قباء")),
    ("الدمام", "dmm", ("الشاطئ", "النزهة")),
    ("الخبر", "khb", ("العقربية", "الراكة")),
    ("الأحساء", "hsa", ("المبرز", "محاسن")),
    ("الطائف", "tif", ("الحوية", "الشفا")),
    ("تبوك", "tuu", ("المروج", "السليمانية")),
    ("بريدة", "brd", ("الريان", "الخليج")),
    ("أبها", "ahb", ("المنسك", "السد")),
    ("حائل", "hal", ("السمراء", "المنتزه")),
]
FIRST = ["عبدالرحمن", "محمد", "عبدالله", "فهد", "سلطان", "خالد", "نايف", "تركي", "بندر", "ماجد", "مشاري", "فيصل", "سعد", "ياسر",
         "عبدالعزيز", "سلمان", "حسن", "علي", "إبراهيم", "يوسف", "وليد", "عادل", "مازن", "هشام", "أنس", "عمر", "حمزة", "أسامة",
         "راشد", "منصور", "طلال", "نواف", "ريان", "زياد", "مهند", "بدر", "صالح", "عبدالملك", "هتان", "مؤيد"]
LAST = ["الشهري", "الغامدي", "الزهراني", "القحطاني", "العتيبي", "المطيري", "الدوسري", "الحربي", "العنزي", "الشمري", "السبيعي",
        "البلوي", "الجهني", "العمري", "الأحمدي", "الرشيدي", "الخالدي", "المالكي", "الثقفي", "الحارثي", "العسيري", "الفيفي",
        "اليامي", "الهاجري", "المري", "الخثعمي", "البقمي", "السهلي", "الدوسري", "القرشي"]
TEAM_WORDS = ["نجوم", "صقور", "شباب", "فرسان"]
BIOS = ["ألعب كل خميس مع الربع.", "أحب الخماسي والضغط العالي.", "أدور فريق ثابت.", "جناح سريع وأحب المراوغة.", "حارس وأحب التحدي.", ""]
POSITIONS = ["gk", "def", "def", "mid", "mid", "fwd"]
STADIUM_KINDS = [
    # (name pattern, size, surface, price, slot minutes)
    ("ملاعب {d} الخماسية", PitchSize.FIVE, Surface.ARTIFICIAL, 220, 60),
    ("ملعب {d} السباعي", PitchSize.SEVEN, Surface.ARTIFICIAL, 320, 90),
]
TITLES = ["خماسي الخميس", "ودية الحي", "تحدي الليل", "سباعي الويكند", "دوري الأصدقاء", "مباراة المتوسطين", "كورة بعد الدوام"]
REVIEW_COMMENTS = ["العشب ممتاز والإضاءة قوية.", "الملعب نظيف والتعامل راقي.", "المواقف قريبة والحجز سهل.",
                   "يحتاج تحسين في دورات المياه.", "أفضل ملعب بالحي!", ""]

MARK = "demo_lg_"


def _user(username, first, last, phone, role=User.Role.PLAYER):
    user, created = User.objects.get_or_create(
        username=username,
        defaults={"first_name": first, "last_name": last, "email": f"{username}@taqseema.test", "phone": phone, "role": role},
    )
    if created:
        user.set_unusable_password()
        user.save(update_fields=["password"])
    return user


def _at(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour % 24, minute))) + timedelta(days=hour // 24)


def _book(stadium, player, start, minutes, used, *, paid=False, now):
    """A confirmed booking, unless the stadium already has one then."""
    end = start + timedelta(minutes=minutes)
    if any(start < e and s < end for s, e in used.setdefault(stadium.pk, [])):
        return None
    used[stadium.pk].append((start, end))
    past = end <= now
    return Booking.objects.create(
        stadium=stadium, player=player, start=start, end=end,
        total_price=(stadium.price_per_hour * minutes / 60).quantize(Decimal("1")), status=Booking.Status.CONFIRMED,
        confirmed_at=start - timedelta(days=2), attendance=Booking.Attendance.PAID if (paid and past) else "",
        recorded_at=end if (paid and past) else None,
    )


def _knockout(tournament, entries, rng, *, stadium, finished, now):
    """A 4-team bracket: semis played; the final played too when ``finished``, otherwise scheduled soon."""
    tournament.bracket_size = 4
    tournament.bracket_published_at = now - timedelta(days=12)
    tournament.save(update_fields=["bracket_size", "bracket_published_at"])
    semis = []
    for slot in range(2):
        home, away = entries[slot * 2], entries[slot * 2 + 1]
        h, a = rng.randint(0, 5), rng.randint(0, 5)
        if h == a:
            h += 1
        when = now - timedelta(days=(9 if finished else 3) - slot, hours=rng.randint(0, 3))
        semis.append(Fixture.objects.create(
            tournament=tournament, round=1, slot=slot, home=home, away=away, home_score=h, away_score=a, stadium=stadium,
            winner=home if h > a else away, status=Fixture.Status.COMPLETED, scheduled_at=when, confirmed_at=when + timedelta(hours=2),
        ))
    final = Fixture(tournament=tournament, round=2, slot=0, home=semis[0].winner, away=semis[1].winner, stadium=stadium)
    if finished:
        h, a = rng.choice([(2, 1), (3, 2), (1, 0), (4, 2)])
        final.home_score, final.away_score, final.winner = h, a, final.home
        final.status, final.scheduled_at = Fixture.Status.COMPLETED, now - timedelta(days=6)
        final.confirmed_at = final.scheduled_at + timedelta(hours=2)
        final.save()
        tournament.champion = final.winner
        tournament.status = Tournament.Status.FINISHED
        tournament.save(update_fields=["champion", "status"])
    else:
        final.scheduled_at = now + timedelta(days=2, hours=3)
        final.save()
        tournament.status = Tournament.Status.ONGOING
        tournament.save(update_fields=["status"])


def seed_league(stdout=None):
    if User.objects.filter(username__startswith=MARK).exists():
        _refresh_photos(stdout)
        return
    with transaction.atomic():
        _build(stdout)
    _refresh_photos(stdout)


def _refresh_photos(stdout=None):
    stadiums = Stadium.objects.filter(owner__username__startswith=MARK).select_related("owner").order_by("pk")
    for i, stadium in enumerate(stadiums):
        set_demo_cover(stadium, SAUDI_PHOTOS[i % len(SAUDI_PHOTOS)], stdout)


def _build(stdout=None):
    rng = random.Random(2026)
    now = timezone.now()
    today = timezone.localdate()
    used = {}

    owners = [_user(f"{MARK}owner{n}", rng.choice(FIRST), rng.choice(LAST), f"+96656900{n:04d}", User.Role.STADIUM_OWNER) for n in range(1, 7)]
    organizers = [
        User.objects.filter(username="demo_organizer").first()
        or _user(f"{MARK}org0", "محمد", "القحطاني", "+966569100000", User.Role.ORGANIZER),
        _user(f"{MARK}org1", "عبدالله", "الغامدي", "+966569100001", User.Role.ORGANIZER),
        _user(f"{MARK}org2", "سلطان", "الدوسري", "+966569100002", User.Role.ORGANIZER),
    ]
    presets = [p["id"] for p in kit_catalog.PRESETS]
    team_names = set(Team.objects.values_list("name", flat=True))
    made = {"players": 0, "teams": 0, "stadiums": 0, "matches": 0, "live": 0, "tournaments": 0, "reviews": 0, "kits": 0}

    for ci, (city, code, districts) in enumerate(CITIES):
        # Players
        players = []
        for i in range(20):
            first, last = FIRST[(ci * 7 + i * 3) % len(FIRST)], LAST[(ci * 5 + i * 7) % len(LAST)]
            user = _user(f"{MARK}{code}{i + 1:02d}", first, last, f"+9665{70 + ci:02d}{i + 1:06d}")
            Profile.objects.filter(user=user).update(
                city=city, position=POSITIONS[i % len(POSITIONS)], preferred_foot=rng.choice(["right", "right", "left", "both"]),
                skill_level=rng.choice([2, 3, 3, 4, 4, 5]), bio=rng.choice(BIOS),
            )
            players.append(user)
        made["players"] += len(players)

        # Stadiums: two per city, owned by six demo owners (two cities each).
        owner = owners[ci // 2]
        stadiums = []
        for (pattern, size, surface, price, minutes), district in zip(STADIUM_KINDS, districts):
            stadium = Stadium.objects.create(
                owner=owner, name=pattern.format(d=district), size=size, surface=surface, city=city, district=f"حي {district}",
                price_per_hour=Decimal(price + rng.choice([0, 20, 40])), slot_minutes=minutes, status=Stadium.Status.APPROVED,
                description=f"ملعب كرة قدم مفتوح بعشب صناعي وإضاءة ليلية في حي {district} بـ{city}.",
                has_parking=True, has_changing_rooms=rng.random() < .7, has_water=True, has_showers=rng.random() < .4,
                has_cafe=rng.random() < .3,
            )
            create_default_hours(stadium)
            WorkingHours.objects.filter(stadium=stadium).update(opens_at=time(8), closes_at=time(2))
            stadiums.append(stadium)
        made["stadiums"] += len(stadiums)

        # Teams: four of five players, with a captain and a vice, and a kit each.
        teams = []
        for t in range(4):
            name = f"{TEAM_WORDS[t]} {districts[t % 2]}"
            if name in team_names:
                name = f"{name} ({city})"
            team_names.add(name)
            squad = players[t * 5:(t + 1) * 5]
            team = Team.objects.create(name=name, captain=squad[0], created_by=squad[0], city=city, is_open=t == 3,
                                       description=f"فريق خماسي من {city}، نلعب كل أسبوع.")
            Membership.objects.create(team=team, player=squad[0], role=Membership.Role.CAPTAIN)
            Membership.objects.create(team=team, player=squad[1], role=Membership.Role.VICE)
            for user in squad[2:]:
                Membership.objects.create(team=team, player=user)
            teams.append(team)
            preset = presets[(ci * 4 + t) % len(presets)]
            config = kit_catalog.preset_config(preset)
            config["team_name"] = name[:30]
            JerseyDesign.objects.create(owner=squad[0], team=team, name=f"طقم {name}"[:60], template=config["template"],
                                        config=config, visibility=JerseyDesign.Visibility.TEAM)
            made["kits"] += 1
        made["teams"] += len(teams)

        # Played matches with ratings and MVP votes, and stadium reviews.
        for k in range(5):
            stadium = stadiums[k % 2]
            day = today - timedelta(days=2 + k * 4 + rng.randint(0, 2))
            booking = _book(stadium, players[(k * 3) % 20], _at(day, 20 + (k % 3)), stadium.slot_minutes, used, paid=True, now=now)
            if booking is None:
                continue
            match = _match_from(booking, players, rng, title=TITLES[k % len(TITLES)], joined=stadium.players - 1)
            if match:
                _after_match(match, rng)
                made["matches"] += 1
            if rng.random() < .7:
                overall = rng.choice([5, 5, 4, 4, 3])
                Review.objects.create(booking=booking, stadium=stadium, player=booking.player, overall=overall,
                                      cleanliness=max(1, overall - rng.choice([0, 0, 1])), pitch=overall,
                                      facilities=max(1, overall - rng.choice([0, 1])), comment=rng.choice(REVIEW_COMMENTS),
                                      reply="شكرًا لك، نورتنا!" if rng.random() < .4 else "")
                made["reviews"] += 1

        # Upcoming open matches this week: some nearly empty, some full with a waiting list.
        for k in range(4):
            stadium = stadiums[k % 2]
            day = today + timedelta(days=1 + k + rng.randint(0, 1))
            booking = _book(stadium, players[(k * 5 + 1) % 20], _at(day, 19 + k), stadium.slot_minutes, used, now=now)
            if booking is None:
                continue
            full = k == 2
            joined = stadium.players - 1 if full else rng.randint(2, stadium.players - 3)
            if _match_from(booking, players, rng, title=TITLES[(k + ci) % len(TITLES)], joined=joined, waiting=2 if full else 0,
                           level=[Level.ANY, Level.INTERMEDIATE, Level.ADVANCED, Level.BEGINNER][k]):
                made["matches"] += 1

        # A match being played right now in the first four cities, so the homepage has something live.
        if ci < 4:
            stadium = stadiums[0]
            start = now.replace(second=0, microsecond=0) - timedelta(minutes=20 + ci * 7)
            booking = _book(stadium, players[19], start, stadium.slot_minutes, used, now=now)
            if booking and _match_from(booking, players, rng, title="مباراة الحين", joined=stadium.players - 1):
                made["live"] += 1

        # A tournament per city: finished, ongoing or open for registration, in turn.
        kind = ci % 3
        organizer = organizers[ci % len(organizers)]
        names = ["كأس {c} للخماسي", "دوري أحياء {c}", "بطولة نجوم {c}"]
        tournament = Tournament.objects.create(
            name=names[kind].format(c=city), organizer=organizer, city=city, stadium=stadiums[0], size=PitchSize.FIVE,
            starts_on=today - timedelta(days=12) if kind < 2 else today + timedelta(days=16),
            registration_closes=today - timedelta(days=16) if kind < 2 else today + timedelta(days=10),
            max_teams=4 if kind < 2 else 8, min_players=5, entry_fee=Decimal(rng.choice([200, 300, 400])),
            prize=rng.choice(["كأس وميداليات", "٣٠٠٠ ريال وكأس", "٥٠٠٠ ريال وكأس"]), status=Tournament.Status.OPEN,
            description=f"بطولة خروج المغلوب لفرق الخماسي في {city}.", rules=DEFAULT_RULES,
        )
        if kind < 2:
            entries = [Entry.objects.create(tournament=tournament, team=team, registered_by=team.captain) for team in teams]
            rng.shuffle(entries)
            _knockout(tournament, entries, rng, stadium=stadiums[0], finished=kind == 0, now=now)
        else:
            for team in teams[:2]:
                Entry.objects.create(tournament=tournament, team=team, registered_by=team.captain)
        made["tournaments"] += 1

    if stdout:
        stdout.write("league   " + ", ".join(f"{v} {k}" for k, v in made.items()))
