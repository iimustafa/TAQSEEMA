"""Demo stadiums and bookings for local development (used by `manage.py seed_demo`)."""
import random
from datetime import time, timedelta
from decimal import Decimal

from django.utils import timezone

from .models import PitchSize, Stadium, Surface, WorkingHours, create_default_hours

DEMO_STADIUMS = [
    {"name": "ملعب النخبة الخماسي", "size": PitchSize.FIVE, "surface": Surface.ARTIFICIAL, "city": "الرياض", "district": "حي النرجس",
     "price_per_hour": Decimal("250"), "description": "خماسي بعشب صناعي جديد وإضاءة LED، جنب طريق أنس بن مالك.",
     "has_parking": True, "has_changing_rooms": True, "has_water": True, "hours": (time(16), time(2))},
    {"name": "ملاعب الصقور", "size": PitchSize.SEVEN, "surface": Surface.ARTIFICIAL, "city": "الرياض", "district": "حي الملقا",
     "price_per_hour": Decimal("320"), "slot_minutes": 90, "description": "سباعي مغطى بشبك، مع مدرجات صغيرة وكافيه.",
     "has_parking": True, "has_cafe": True, "has_showers": True, "has_changing_rooms": True, "hours": (time(17), time(1))},
    {"name": "ملعب حطين", "size": PitchSize.FIVE, "surface": Surface.ARTIFICIAL, "city": "الرياض", "district": "حي حطين",
     "price_per_hour": Decimal("280"), "description": "خماسي مفتوح بعشب صناعي ومظلات جانبية وإضاءة قوية.",
     "has_parking": True, "has_water": True, "hours": (time(8), time(23))},
    {"name": "ملعب الكورنيش", "size": PitchSize.ELEVEN, "surface": Surface.NATURAL, "city": "جدة", "district": "حي الشاطئ",
     "price_per_hour": Decimal("600"), "slot_minutes": 120, "description": "ملعب عشب طبيعي مقاس كامل، مناسب للبطولات.",
     "has_parking": True, "has_changing_rooms": True, "has_showers": True, "hours": (time(16), time(0))},
    {"name": "ملاعب الفيصلية السداسية", "size": PitchSize.SIX, "surface": Surface.ARTIFICIAL, "city": "الدمام", "district": "حي الفيصلية",
     "price_per_hour": Decimal("200"), "description": "ثلاث ملاعب سداسية بعشب صناعي، إضاءة كاملة.",
     "has_changing_rooms": True, "has_water": True, "hours": (time(15), time(23))},
]


def seed_stadiums(owner, player, stdout=None):
    # Taqseema lists football pitches only: the demo's old indoor hall becomes an open pitch.
    Stadium.objects.filter(owner=owner, owner__email__endswith="@taqseema.test", name="صالة حطين المغطاة").update(
        name="ملعب حطين", surface=Surface.ARTIFICIAL, description="خماسي مفتوح بعشب صناعي ومظلات جانبية وإضاءة قوية.",
    )
    for data in DEMO_STADIUMS:
        data = dict(data)
        opens, closes = data.pop("hours")
        stadium, created = Stadium.objects.get_or_create(
            owner=owner, name=data["name"], defaults={**data, "status": Stadium.Status.APPROVED},
        )
        create_default_hours(stadium)
        if created:
            WorkingHours.objects.filter(stadium=stadium).update(opens_at=opens, closes_at=closes)
        if stdout:
            stdout.write(f"{'created' if created else 'exists '}  stadium  {stadium.name}")

    # Owner-side settings worth seeing: flexible prices on one stadium, approval on another.
    Stadium.objects.filter(owner=owner, name="ملعب النخبة الخماسي", peak_price_per_hour__isnull=True).update(
        peak_price_per_hour=Decimal("300"), peak_starts_at=time(21), weekend_price_per_hour=Decimal("280"),
    )
    Stadium.objects.filter(owner=owner, name="ملاعب الصقور").update(requires_approval=True)
    attach_demo_covers(owner, stdout)

    seed_history(owner, player, stdout)


# Free-licensed photos of football pitches in Saudi Arabia (credits in stadiums/demo_media/CREDITS.md).
SAUDI_PHOTOS = [
    "sa-taif-turf.jpg", "sa-rass.jpg", "sa-ahsa.jpg", "sa-dammam-night.jpg", "sa-unaizah.jpg",
    "sa-kharj.jpg", "sa-hail.jpg", "sa-fateh.jpg", "sa-sportcity.jpg",
]
DEMO_COVERS = {
    "ملعب النخبة الخماسي": "sa-taif-turf.jpg",
    "ملاعب الصقور": "sa-rass.jpg",
    "ملعب حطين": "sa-kharj.jpg",
    "ملعب الكورنيش": "sa-dammam-night.jpg",
    "ملاعب الفيصلية السداسية": "sa-ahsa.jpg",
}
DEMO_COVER_PREFIX = "stadiums/covers/demo-"


def set_demo_cover(stadium, photo, stdout=None):
    """Give a demo stadium a photo. Only an empty cover, or one this seed put there before, is replaced: a photo
    an owner uploaded is never touched, and only demo accounts' stadiums are changed."""
    from pathlib import Path

    from django.core.files import File

    if not stadium.owner.email.endswith("@taqseema.test"):
        return
    if stadium.cover and not stadium.cover.name.startswith(DEMO_COVER_PREFIX):
        return
    if stadium.cover and stadium.cover.name.startswith(f"{DEMO_COVER_PREFIX}{Path(photo).stem}"):
        return  # already this photo
    source = Path(__file__).resolve().parent / "demo_media" / photo
    if not source.exists():
        return
    with source.open("rb") as handle:
        stadium.cover.save(f"demo-{source.name}", File(handle), save=False)
    Stadium.objects.filter(pk=stadium.pk).update(cover=stadium.cover.name)
    if stdout:
        stdout.write(f"photo    stadium  {stadium.name}")


def attach_demo_covers(owner, stdout=None):
    for stadium in Stadium.objects.filter(owner=owner, name__in=DEMO_COVERS).select_related("owner"):
        set_demo_cover(stadium, DEMO_COVERS[stadium.name], stdout)


DEMO_CUSTOMERS = [
    ("فهد", "الدوسري"), ("سلمان", "القرني"), ("ناصر", "الشهري"), ("عبدالله", "المطيري"),
    ("تركي", "الغامدي"), ("ماجد", "العنزي"), ("يزيد", "الزهراني"), ("بدر", "السبيعي"),
]
COMMENTS = [
    "العشب ممتاز والإضاءة قوية.", "الملعب نظيف والتعامل راقي.", "يحتاج تحسين في دورات المياه.",
    "أفضل ملعب جربته بالحي!", "المواقف زحمة وقت الذروة.", "",
]


def demo_customers(player):
    from accounts.models import User

    people = [player]
    for i, (first, last) in enumerate(DEMO_CUSTOMERS, start=10):
        user, created = User.objects.get_or_create(
            username=f"demo_c{i}",
            defaults={"first_name": first, "last_name": last, "email": f"demo_c{i}@taqseema.test", "phone": f"+9665000000{i}"},
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])
        people.append(user)
    return people


def seed_history(owner, player, stdout=None, days=150):
    """Months of bookings for the owner's dashboard: paid, no-shows, unrecorded, cancelled, pending, plus reviews."""
    from bookings.models import Booking, Review

    from .models import Closure

    now = timezone.now()
    stadiums = list(Stadium.objects.filter(owner=owner, status=Stadium.Status.APPROVED).prefetch_related("working_hours"))
    if not stadiums or Booking.objects.filter(stadium__owner=owner, end__lte=now).exists():
        return
    rng = random.Random(2026)
    people = demo_customers(player)
    today = timezone.localdate()
    created = 0
    for back in range(days, -15, -1):
        day = today - timedelta(days=back)
        busy = 2 if day.weekday() in (3, 4) else 1  # Thursday and Friday nights are busier
        for stadium in stadiums:
            slots = stadium.slots_for(day, now=now)
            for slot in rng.sample(slots, min(len(slots), rng.randint(0, busy + 1))):
                if slot["taken"]:
                    continue
                who = rng.choice(people)
                past = slot["end"] <= now
                status, attendance = Booking.Status.CONFIRMED, ""
                roll = rng.random()
                if roll < 0.07:
                    status = Booking.Status.CANCELLED
                elif stadium.requires_approval and not past and roll < 0.35:
                    status = Booking.Status.PENDING
                elif past and back > 3:
                    attendance = Booking.Attendance.NO_SHOW if roll < 0.11 else Booking.Attendance.PAID
                booking = Booking.objects.create(
                    stadium=stadium, player=who, start=slot["start"], end=slot["end"], total_price=slot["price"],
                    status=status, attendance=attendance, recorded_at=slot["end"] if attendance else None,
                    confirmed_at=None if status == Booking.Status.PENDING else slot["start"] - timedelta(days=2),
                    cancelled_at=slot["start"] - timedelta(hours=6) if status == Booking.Status.CANCELLED else None,
                    cancelled_by=who if status == Booking.Status.CANCELLED else None,
                )
                created += 1
                if attendance == Booking.Attendance.PAID and rng.random() < 0.25:
                    overall = rng.choice([5, 5, 4, 4, 4, 3, 2])
                    clamp = lambda v: max(1, min(5, v))  # noqa: E731
                    Review.objects.create(
                        booking=booking, stadium=stadium, player=who, overall=overall,
                        cleanliness=clamp(overall + rng.choice([-1, 0, 0, 1])), pitch=clamp(overall + rng.choice([-1, 0, 1])),
                        facilities=clamp(overall + rng.choice([-1, 0, 0])), comment=rng.choice(COMMENTS),
                        reply="شكرًا لك، نتشرف فيك دايم!" if rng.random() < 0.4 else "",
                    )
    # A maintenance block next week so the calendar shows one.
    first = stadiums[0]
    day = today + timedelta(days=5)
    window = first.opening_window(day)
    if window and not first.bookings.active().filter(start__lt=window[0] + timedelta(hours=2), end__gt=window[0]).exists():
        Closure.objects.create(stadium=first, kind=Closure.Kind.MAINTENANCE, start=window[0], end=window[0] + timedelta(hours=2),
                               note="صيانة الإضاءة")
    if stdout:
        stdout.write(f"created  {created} demo bookings with payments, no-shows and reviews")
