"""Demo data for the player area (used by `manage.py seed_demo`): players with profiles, teams, open and played
matches with ratings and MVP votes, tournaments, marketplace services and a few notifications.

Built directly on the models (not the services) so seeding doesn't print dozens of emails and SMS.
"""
import random
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from accounts.models import Profile, User
from bookings.models import Booking
from market.models import Category, Service, ServiceRequest
from matches.models import Level, Match, MvpVote, Participant, PlayerRating
from notifications.models import Notification
from teams.models import Invite, Membership, Team
from tournaments.rules import DEFAULT_RULES
from tournaments.models import Entry, Fixture, Tournament

POSITIONS = ["gk", "def", "def", "mid", "mid", "mid", "fwd", "fwd"]
EXTRA_PLAYERS = [
    ("راكان", "الحربي"), ("مشعل", "العتيبي"), ("عمر", "الشمري"), ("حمد", "الرشيدي"),
    ("زياد", "القحطاني"), ("خالد", "البقمي"), ("سعود", "العمري"), ("نواف", "الجهني"),
]
RATING_COMMENTS = ["تمريراته دقيقة", "لاعب جماعي ومحترم", "سريع ويضغط كثير", "حارس ثابت", "يحتاج يلعب أسرع", "", "", ""]


def _players(base):
    people = list(base)
    for i, (first, last) in enumerate(EXTRA_PLAYERS, start=20):
        user, created = User.objects.get_or_create(
            username=f"demo_p{i}",
            defaults={"first_name": first, "last_name": last, "email": f"demo_p{i}@taqseema.test", "phone": f"+9665000000{i}"},
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])
        people.append(user)
    return people


def _profiles(people, rng):
    for i, user in enumerate(people):
        Profile.objects.filter(user=user, position="").update(
            position=POSITIONS[i % len(POSITIONS)], preferred_foot=rng.choice(["right", "right", "left", "both"]),
            skill_level=rng.choice([2, 3, 3, 4, 4, 5]), city="الرياض",
            bio=rng.choice(["ألعب كل خميس مع الربع.", "أحب الخماسي والضغط العالي.", "أدور فريق ثابت بالرياض.", ""]),
        )


def _team(name, captain, members, is_open=False, description=""):
    team, created = Team.objects.get_or_create(name=name, defaults={"captain": captain, "created_by": captain, "city": "الرياض",
                                                                    "is_open": is_open, "description": description})
    if created:
        Membership.objects.get_or_create(team=team, player=captain, defaults={"role": Membership.Role.CAPTAIN})
        for user in members:
            Membership.objects.get_or_create(team=team, player=user)
    return team


def _match_from(booking, people, rng, *, title="", level=Level.ANY, joined=None, waiting=0, team=None, also=None):
    """Open ``booking`` as a match with ``joined`` other players. ``also`` (a user) is always one of them."""
    if Match.objects.filter(booking=booking).exists():
        return None
    stadium = booking.stadium
    capacity = stadium.players
    match = Match.objects.create(
        booking=booking, organizer=booking.player, stadium=stadium, start=booking.start, end=booking.end,
        title=title, level=level, capacity=capacity, fee=Decimal(round(booking.total_price / capacity)), team=team,
        description="نجيب الكورة والأطقم. تعال قبل الموعد بربع ساعة.",
    )
    others = [p for p in people if p.pk not in (booking.player_id, getattr(also, "pk", None))]
    rng.shuffle(others)
    if also is not None:
        others.insert(0, also)
    count = min(joined if joined is not None else rng.randint(3, capacity - 1), capacity - 1, len(others))
    queued = booking.start - timedelta(days=3)
    Participant.objects.create(match=match, player=booking.player, queued_at=queued)
    for i, user in enumerate(others[:count]):
        Participant.objects.create(match=match, player=user, queued_at=queued + timedelta(minutes=10 * (i + 1)))
    for i, user in enumerate(others[count:count + waiting]):
        Participant.objects.create(match=match, player=user, status=Participant.Status.WAITING, queued_at=queued + timedelta(hours=10 + i))
    return match


def _after_match(match, rng, *, votes=True):
    entries = list(match.participants.filter(status=Participant.Status.JOINED))
    for entry in entries:
        entry.checked_in_at = match.start - timedelta(minutes=rng.randint(2, 15))
        entry.save(update_fields=["checked_in_at"])
    players = [e.player for e in entries]
    star = rng.choice(players)
    for rater in players:
        for rated in rng.sample(players, min(3, len(players))):
            if rated == rater:
                continue
            score = 5 if rated == star else rng.choice([3, 4, 4, 5])
            PlayerRating.objects.get_or_create(match=match, rater=rater, rated=rated, defaults={"score": score, "comment": rng.choice(RATING_COMMENTS)})
        if votes:
            nominee = star if rater != star and rng.random() < 0.7 else rng.choice([p for p in players if p != rater])
            MvpVote.objects.get_or_create(match=match, voter=rater, defaults={"nominee": nominee})


def _knockout(tournament, entries, rng):
    """Play a whole 4-team knockout with results."""
    size = 4
    tournament.bracket_size = size
    tournament.save(update_fields=["bracket_size"])
    semis = []
    for slot in range(2):
        home, away = entries[slot * 2], entries[slot * 2 + 1]
        h, a = rng.randint(0, 5), rng.randint(0, 5)
        if h == a:
            h += 1
        semis.append(Fixture.objects.create(tournament=tournament, round=1, slot=slot, home=home, away=away, home_score=h, away_score=a,
                                            winner=home if h > a else away, status=Fixture.Status.COMPLETED, scheduled_at=timezone.now() - timedelta(days=12)))
    h, a = 3, 2
    final = Fixture.objects.create(tournament=tournament, round=2, slot=0, home=semis[0].winner, away=semis[1].winner,
                                   home_score=h, away_score=a, winner=semis[0].winner, status=Fixture.Status.COMPLETED, scheduled_at=timezone.now() - timedelta(days=10))
    tournament.champion = final.winner
    tournament.status = Tournament.Status.FINISHED
    tournament.save(update_fields=["champion", "status"])


def seed_player_area(player, organizer, owner, stdout=None):
    if Match.objects.exists() or Team.objects.exists():
        return
    rng = random.Random(7)
    now = timezone.now()
    from stadiums.demo import demo_customers

    people = _players(demo_customers(player))
    _profiles(people, rng)
    Profile.objects.filter(user=player).update(skill_level=4, position="mid", city="الرياض")

    # Teams
    others = [p for p in people if p != player]
    falcons = _team("النرجس الرياضي", player, others[0:5], description="فريق خماسي نلعب كل خميس بالنرجس.")
    stars = _team("اتحاد الملقا", others[5], others[6:11], is_open=True, description="فريق مفتوح، حيّاك تنضم.")
    lions = _team("نادي حطين", others[11], others[12:16] + [others[1]])
    hawks = _team("شباب العارض", others[2], others[3:4] + others[7:10] + [others[15]])
    Invite.objects.get_or_create(team=stars, invited=player, status=Invite.Status.PENDING, defaults={"invited_by": stars.captain})

    # Played matches: one with voting closed (MVP decided), one that ended yesterday (voting open now).
    played = (
        Booking.objects.confirmed().filter(stadium__owner=owner, attendance=Booking.Attendance.PAID, end__lte=now - timedelta(days=4))
        .exclude(player=player).order_by("-start")
    )
    made = 0
    for booking in played[:6]:
        match = _match_from(booking, people, rng, joined=booking.stadium.players - 1, also=player)
        if match:
            _after_match(match, rng)
            made += 1
    recent = Booking.objects.confirmed().filter(stadium__owner=owner, end__lte=now - timedelta(hours=2),
                                                 end__gte=now - timedelta(hours=settings.MATCH_VOTE_HOURS - 6)).exclude(player=player).first()
    if recent:
        match = _match_from(recent, people, rng, title="خماسي أمس الودي", joined=recent.stadium.players - 1, also=player)
        if match:
            entries = list(match.participants.filter(status=Participant.Status.JOINED).exclude(player=player))
            for rater in [e.player for e in entries[:4]]:
                PlayerRating.objects.get_or_create(match=match, rater=rater, rated=player, defaults={"score": 5, "comment": "قائد بالملعب"})
            made += 1

    # Upcoming open matches.
    soon = (
        Booking.objects.confirmed().filter(stadium__owner=owner, start__gte=now + timedelta(hours=4), start__lte=now + timedelta(days=12))
        .exclude(player=player).order_by("start")
    )
    titles = ["خماسي الخميس", "مباراة ودية للمتوسطين", "سباعي نهاية الأسبوع", "دوري الحي", "تحدي الليل"]
    levels = [Level.ANY, Level.INTERMEDIATE, Level.ADVANCED, Level.ANY, Level.BEGINNER]
    used_players = set()
    for i, booking in enumerate(soon[:8]):
        if booking.player_id in used_players:
            continue
        used_players.add(booking.player_id)
        full = i == 1
        match = _match_from(booking, [p for p in people if p != player], rng, title=titles[i % len(titles)], level=levels[i % len(levels)],
                            joined=booking.stadium.players - 1 if full else None, waiting=2 if full else 0,
                            also=player if i in (0, 2) else None)
        made += 1 if match else 0

    # The demo player's own next booking, opened as a team match.
    mine = Booking.objects.confirmed().filter(player=player, start__gt=now).order_by("start").first()
    if mine:
        _match_from(mine, [m.player for m in falcons.memberships.select_related("player")] + people, rng, title="تمرين النرجس الرياضي",
                    team=falcons, joined=4)

    # Tournaments by the organizer.
    today = timezone.localdate()
    cup = Tournament.objects.create(
        name="كأس الرياض للخماسي", organizer=organizer, city="الرياض", stadium=owner.stadiums.filter(size="5").first(), size="5",
        starts_on=today + timedelta(days=18), registration_closes=today + timedelta(days=14), max_teams=8, min_players=5,
        entry_fee=Decimal("400"), prize="٥٠٠٠ ريال وكأس", status=Tournament.Status.OPEN,
        description="بطولة خروج المغلوب لفرق الخماسي بالرياض.",
        rules=DEFAULT_RULES,
    )
    for team in (stars, lions):
        Entry.objects.create(tournament=cup, team=team, registered_by=team.captain)
    past = Tournament.objects.create(
        name="بطولة رمضان الودية", organizer=organizer, city="الرياض", size="5", starts_on=today - timedelta(days=12),
        registration_closes=today - timedelta(days=16), max_teams=4, min_players=5, prize="كأس وميداليات", status=Tournament.Status.ONGOING,
        description="بطولة ودية بين فرق الحي.", rules=DEFAULT_RULES,
    )
    entries = [Entry.objects.create(tournament=past, team=team, registered_by=team.captain) for team in (falcons, lions, stars, hawks)]
    _knockout(past, entries, rng)

    # Marketplace
    provider, created = User.objects.get_or_create(
        username="demo_provider",
        defaults={"first_name": "ريان", "last_name": "الزهراني", "email": "demo_provider@taqseema.test", "phone": "+966500000004", "role": User.Role.PROVIDER},
    )
    if created:
        from accounts.management.commands.seed_demo import DEMO_PASSWORD

        provider.set_password(DEMO_PASSWORD)
        provider.save()
    services = [
        (Category.PHOTOGRAPHER, "تصوير مباريات فيديو وصور", "الرياض", 350, Service.Unit.MATCH, "تصوير المباراة كاملة بكاميرتين مع ملخص أهداف خلال ٢٤ ساعة."),
        (Category.REFEREE, "حكم معتمد للمباريات الودية", "الرياض", 150, Service.Unit.MATCH, "حكم بخبرة ٨ سنوات في الدوريات الشعبية، معه صافرة وكروت."),
        (Category.COMMENTATOR, "تعليق حماسي على مباراتك", "الرياض", 200, Service.Unit.MATCH, "تعليق صوتي مباشر بسماعة، يخلي مباراتك كأنها نهائي."),
        (Category.KIT_DESIGNER, "تصميم أطقم فرق", "جدة", 900, Service.Unit.PROJECT, "تصميم وتنفيذ ١٢ طقم مع الأسماء والأرقام."),
        (Category.OTHER, "تنظيم دوريات الأحياء", "الرياض", 1200, Service.Unit.DAY, "ننظم دوري كامل: جدول، حكام، جوائز."),
    ]
    for category, title, city, price, unit, description in services:
        service, _ = Service.objects.get_or_create(provider=provider, title=title, defaults={
            "category": category, "city": city, "price": Decimal(price), "unit": unit, "description": description,
        })
    first = Service.objects.filter(provider=provider).first()
    ServiceRequest.objects.get_or_create(service=first, requester=player, defaults={
        "needed_on": today + timedelta(days=6), "details": "تصوير مباراة خماسي ساعة، ملعب النخبة الساعة ٩ بالليل.",
        "status": ServiceRequest.Status.ACCEPTED, "provider_note": "أبشر، بكون هناك قبل بربع ساعة.",
    })

    # A few notifications so the bell has something to show.
    for kind, title, body, url in [
        (Notification.Kind.TEAM, "تم إرسال دعوة للانضمام إلى فريق", f"{stars.captain} يدعوك تنضم لفريق {stars}.", "/me/#invites"),
        (Notification.Kind.RATING, "حصلت على تقييم جديد ⭐", "لاعب قيّم أداءك في خماسي أمس الودي.", "/me/passport/"),
        (Notification.Kind.SERVICE, "انقبل طلبك ✅", f"{first} — مقبول.", "/market/requests/"),
    ]:
        Notification.objects.create(user=player, kind=kind, title=title, body=body, url=url)
    if stdout:
        stdout.write(f"created  {Team.objects.count()} teams, {made} matches, 2 tournaments, {len(services)} services")
