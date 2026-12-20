from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.permissions import role_required
from bookings.models import Booking
from notifications import routing

from . import home_data
from .forms import ClosureForm, PhotoForm, PricingForm, StadiumFilterForm, StadiumForm, WorkingHoursFormSet
from .models import Closure, PitchSize, Stadium, StadiumPhoto, create_default_hours

PAGE_SIZE = 9
owner_required = role_required(User.Role.STADIUM_OWNER)


def date_choices(days=None):
    today = timezone.localdate()
    days = days or 14
    return [today + timedelta(days=i) for i in range(days)]


def stadium_list(request):
    if request.user.is_authenticated and request.user.is_organizer:
        messages.info(request, "حساب المنظم ما يحجز ملاعب. ملعب البطولة تختاره من إعدادات البطولة.")
        return redirect("player:home")
    if request.user.is_authenticated and request.user.is_provider:
        messages.info(request, "حساب مقدم الخدمة ما يحجز ملاعب. الحجز من حساب لاعب.")
        return redirect("player:home")
    form = StadiumFilterForm(request.GET or None)
    stadiums = Stadium.objects.public().prefetch_related("working_hours")
    day = None
    if form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            q = data["q"].strip()
            stadiums = stadiums.filter(Q(name__icontains=q) | Q(district__icontains=q) | Q(description__icontains=q))
        for field in ("city", "size", "surface"):
            if data[field]:
                stadiums = stadiums.filter(**{field: data[field]})
        if data["max_price"] is not None:
            stadiums = stadiums.filter(price_per_hour__lte=data["max_price"])
        if data["lighting"]:
            stadiums = stadiums.filter(has_lighting=True)
        if data["parking"]:
            stadiums = stadiums.filter(has_parking=True)
        stadiums = stadiums.order_by({
            "price": "price_per_hour", "-price": "-price_per_hour", "name": "name",
        }.get(data["sort"], "-created_at"))
        day = data["date"]

    if day:
        # Availability depends on hours and bookings, so it's checked per stadium in Python.
        stadiums = [s for s in stadiums if s.has_free_slot(day)]

    page = Paginator(stadiums, PAGE_SIZE).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "stadiums/list.html", {
        "form": form,
        "page": page,
        "query": query.urlencode(),
        "day": day,
        "active_filters": form.active_count(),
    })


def stadium_detail(request, pk):
    stadium = get_object_or_404(
        Stadium.objects.visible_to(request.user).select_related("owner").prefetch_related("working_hours", "photos"), pk=pk,
    )
    days = date_choices(min(14, settings.BOOKING_WINDOW_DAYS + 1))
    day = parse_date(request.GET.get("date") or "") or days[0]
    if day not in days:
        day = days[0]
    slots = stadium.slots_for(day)
    hours = sorted(stadium.working_hours.all(), key=lambda h: (h.weekday + 1) % 7)
    reviews = stadium.reviews.select_related("player")
    rating = reviews.aggregate(
        count=Count("id"), overall=Avg("overall"), cleanliness=Avg("cleanliness"), pitch=Avg("pitch"), facilities=Avg("facilities"),
    )
    return render(request, "stadiums/detail.html", {
        "reviews": reviews[:6],
        "rating": rating,
        "slot_choices": range(stadium.min_slots, settings.BOOKING_MAX_SLOTS + 1),
        "stadium": stadium,
        "days": days,
        "day": day,
        "slots": slots,
        "free_count": sum(1 for s in slots if s["available"]),
        "hours": hours,
        "is_owner": request.user == stadium.owner,
        "max_slots": settings.BOOKING_MAX_SLOTS,
        "cancel_hours": settings.BOOKING_CANCEL_HOURS,
    })


# ---- Owner area --------------------------------------------------------

def owned_stadium(request, pk):
    stadium = get_object_or_404(Stadium, pk=pk)
    if stadium.owner != request.user and not (request.user.is_staff or request.user.is_superuser):
        raise PermissionDenied("هالملعب مو لك.")
    return stadium


@owner_required
def my_stadiums(request):
    now = timezone.now()
    paid = Q(bookings__status=Booking.Status.CONFIRMED, bookings__attendance=Booking.Attendance.PAID)
    stadiums = (
        Stadium.objects.filter(owner=request.user)
        .annotate(
            upcoming=Count("bookings", filter=Q(bookings__status__in=Booking.HOLDING, bookings__end__gt=now)),
            pending=Count("bookings", filter=Q(bookings__status=Booking.Status.PENDING, bookings__start__gt=now)),
            revenue=Sum("bookings__total_price", filter=paid),
        )
        .order_by("name")
    )
    # Separate query: averaging reviews in the same join would multiply the booking totals.
    ratings = dict(
        Stadium.objects.filter(owner=request.user).annotate(r=Avg("reviews__overall")).values_list("pk", "r")
    )
    for stadium in stadiums:
        stadium.rating = ratings.get(stadium.pk)
    return render(request, "stadiums/mine.html", {"stadiums": stadiums, "section": "stadiums"})


@owner_required
def stadium_create(request):
    form = StadiumForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            stadium = form.save(commit=False)
            stadium.owner = request.user
            if request.user.is_staff or request.user.is_superuser:
                stadium.status = Stadium.Status.APPROVED
            stadium.save()
            create_default_hours(stadium)
            if stadium.status == Stadium.Status.PENDING:
                transaction.on_commit(lambda: routing.stadium_submitted(stadium))
        messages.success(request, "تمام، أضفنا ملعبك. ضبط أوقات العمل، وبيظهر للاعبين بعد ما نراجعه.")
        return redirect("stadiums:hours", pk=stadium.pk)
    return render(request, "stadiums/form.html", {"form": form, "is_new": True, "section": "stadiums"})


@owner_required
def stadium_edit(request, pk):
    stadium = owned_stadium(request, pk)
    form = StadiumForm(request.POST or None, request.FILES or None, instance=stadium)
    if request.method == "POST" and form.is_valid():
        stadium = form.save(commit=False)
        resubmitted = stadium.status == Stadium.Status.REJECTED
        if resubmitted:
            stadium.status = Stadium.Status.PENDING
            stadium.review_note = ""
        stadium.save()
        if resubmitted:
            routing.stadium_submitted(stadium, again=True)
        messages.success(request, "انحفظت بيانات الملعب.")
        return redirect("stadiums:mine")
    return render(request, "stadiums/form.html", {"form": form, "stadium": stadium, "is_new": False, "section": "stadiums"})


@owner_required
def stadium_hours(request, pk):
    """Pricing & availability: prices, booking rules, weekly hours and closures."""
    stadium = owned_stadium(request, pk)
    create_default_hours(stadium)
    queryset = stadium.working_hours.all()
    pricing = PricingForm(request.POST or None, instance=stadium)
    formset = WorkingHoursFormSet(request.POST or None, queryset=queryset)
    if request.method == "POST" and pricing.is_valid() and formset.is_valid():
        with transaction.atomic():
            pricing.save()
            formset.save()
        messages.success(request, "انحفظت الأسعار وأوقات العمل.")
        return redirect("stadiums:hours", pk=stadium.pk)
    forms = sorted(formset.forms, key=lambda f: (f.instance.weekday + 1) % 7)
    return render(request, "stadiums/hours.html", {
        "stadium": stadium, "pricing": pricing, "formset": formset, "forms": forms, "section": "stadiums",
        "closures": stadium.closures.filter(end__gt=timezone.now()),
        "closure_form": ClosureForm(stadium=stadium, initial={"first_day": timezone.localdate(), "all_day": True}),
    })


@owner_required
@require_POST
def closure_add(request, pk):
    stadium = owned_stadium(request, pk)
    form = ClosureForm(request.POST, stadium=stadium)
    if form.is_valid():
        closure = form.save()
        messages.success(request, f"تم: {closure.get_kind_display()}، والأوقات هذي ما تنحجز.")
    else:
        messages.error(request, " ".join(e for errors in form.errors.values() for e in errors))
    return redirect(next_or(request, "stadiums:hours", pk=stadium.pk))


@owner_required
@require_POST
def closure_delete(request, pk, closure_pk):
    stadium = owned_stadium(request, pk)
    get_object_or_404(Closure, pk=closure_pk, stadium=stadium).delete()
    messages.info(request, "انشال الإغلاق، والأوقات رجعت متاحة.")
    return redirect(next_or(request, "stadiums:hours", pk=stadium.pk))


def next_or(request, name, **kwargs):
    from django.utils.http import url_has_allowed_host_and_scheme

    target = request.POST.get("next")
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return target
    return reverse(name, kwargs=kwargs)


@owner_required
def stadium_photos(request, pk):
    stadium = owned_stadium(request, pk)
    form = PhotoForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        if stadium.photos.count() >= 10:
            messages.error(request, "وصلت الحد: ١٠ صور للملعب.")
        else:
            photo = form.save(commit=False)
            photo.stadium = stadium
            photo.save()
            messages.success(request, "انضافت الصورة.")
        return redirect("stadiums:photos", pk=stadium.pk)
    return render(request, "stadiums/photos.html", {"stadium": stadium, "form": form, "photos": stadium.photos.all(), "section": "stadiums"})


@owner_required
@require_POST
def photo_delete(request, pk, photo_pk):
    stadium = owned_stadium(request, pk)
    photo = get_object_or_404(StadiumPhoto, pk=photo_pk, stadium=stadium)
    photo.image.delete(save=False)
    photo.delete()
    messages.info(request, "انحذفت الصورة.")
    return redirect("stadiums:photos", pk=stadium.pk)


@owner_required
@require_POST
def stadium_toggle(request, pk):
    stadium = owned_stadium(request, pk)
    stadium.is_active = not stadium.is_active
    stadium.save(update_fields=["is_active", "updated_at"])
    if stadium.is_active:
        messages.success(request, f"{stadium} صار يستقبل حجوزات.")
    else:
        messages.info(request, f"وقّفنا الحجوزات الجديدة في {stadium}. الحجوزات الحالية باقية.")
    return redirect("stadiums:mine")


@owner_required
def stadium_bookings(request, pk):
    stadium = owned_stadium(request, pk)
    return redirect(f"{reverse('owner:bookings')}?stadium={stadium.pk}")


# Homepage video banner: short muted clips under free licences (credits in static/video/CREDITS.md).
HERO_CLIPS = [
    {"video": "video/Header.mp4", "poster": "video/Header-poster.jpg", "label": "ممر الملعب تحت الأضواء"},
]


def home(request):
    if request.user.is_authenticated and request.user.has_own_desk:
        return redirect("player:home")  # the landing page sells stadium booking, which organizers and providers don't do
    today = timezone.localdate()
    return render(request, "home.html", {
        "featured": Stadium.objects.public().order_by("-created_at")[:3],
        "finder_days": [(today, "اليوم"), (today + timedelta(days=1), "بكرة")] + [
            (today + timedelta(days=i), None) for i in range(2, 7)
        ],
        "cities": Stadium.objects.public().order_by("city").values_list("city", flat=True).distinct(),
        "sizes": PitchSize.choices,
        "hero_clips": HERO_CLIPS,
        "pulse": home_data.pulse(),
        "live": home_data.live_now(),
        "table": home_data.standings(),
        "board": home_data.city_board(),
        "role_cards": role_cards(request.user),
    })


ROLE_CARDS = [
    ("player", "player", "اللاعب", "انضم للمباريات، احجز ملعبك، وكوّن جوازك وسجلك.", "img/home/feat-2.jpg", "var(--mint)"),
    ("owner", "stadium_owner", "مالك الملعب", "اعرض ملعبك، وتابع حجوزاتك ودخلك.", "img/home/role-b.jpg", "var(--vio-2)"),
    ("organizer", "organizer", "منظّم البطولات", "من التسجيل والقرعة إلى التتويج.", "img/home/feat-3.jpg", "var(--gold)"),
    ("provider", "provider", "مقدّم الخدمة", "حكم، معلّق، مصوّر أو مصمم أطقم.", "img/home/role-a.jpg", "#FF7AA2"),
    ("scout", "scout", "كشّاف المواهب", "اكتشف اللاعبين وتابع تطورهم.", "img/home/night.jpg", "#5AB8FF"),
]


def role_cards(user):
    """The homepage role cards, each saying what a click will do for this visitor."""
    cards = []
    for area, role, title, text, image, color in ROLE_CARDS:
        if not user.is_authenticated:
            state, action = "guest", "ادخل أو سجّل ←"
        elif user.role == role:
            state, action = "mine", "افتح لوحتك ←"
        else:
            state, action = "other", "مو لحسابك"
        cards.append({"area": area, "title": title, "text": text, "image": image, "color": color, "state": state, "action": action})
    return cards
