import csv
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.formats import date_format
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.forms import ProfileUpdateForm, UserUpdateForm
from accounts.models import User
from accounts.permissions import role_required
from bookings.models import Booking, Review
from bookings.services import BookingError, accept_booking, cancel_booking, record_attendance, reject_booking, reply_review
from stadiums.forms import ClosureForm
from stadiums.models import WEEKDAYS, Stadium

from . import stats
from .forms import BookingFilterForm, NotificationForm, ReplyForm, ReportFilterForm

owner_required = role_required(User.Role.STADIUM_OWNER)


def my_stadiums(user):
    return Stadium.objects.filter(owner=user).order_by("name")


def owned_booking(request, reference):
    booking = get_object_or_404(Booking.objects.select_related("stadium", "stadium__owner", "player"), reference=reference)
    if not booking.is_manager(request.user):
        raise Http404
    return booking


def safe_next(request, fallback):
    target = request.POST.get("next") or request.GET.get("next")
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return target
    return fallback


# ---- Overview ------------------------------------------------------------

@owner_required
def overview(request):
    context = stats.overview(request.user)
    context["section"] = "overview"
    context["day_bars"] = bars_by_day(context["days"])
    context["weekday_bars"] = bars_by_weekday(context["weekdays"])
    return render(request, "owner/overview.html", context)


# ---- Bookings ------------------------------------------------------------

BOOKING_TABS = [
    ("all", "الكل"),
    ("pending", "بانتظار الموافقة"),
    ("upcoming", "مؤكدة جاية"),
    ("due", "بانتظار الدفع"),
    ("completed", "مكتملة"),
    ("no_show", "ما حضروا"),
    ("cancelled", "ملغية ومرفوضة"),
]


def filter_by_tab(qs, tab, now):
    return {
        "pending": qs.filter(status=Booking.Status.PENDING, start__gt=now),
        "upcoming": qs.filter(status=Booking.Status.CONFIRMED, end__gt=now),
        "due": qs.due(now),
        "completed": qs.paid(),
        "no_show": qs.confirmed().filter(attendance=Booking.Attendance.NO_SHOW),
        "cancelled": qs.filter(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED]),
    }.get(tab, qs)


@owner_required
def bookings(request):
    now = timezone.now()
    stadiums = my_stadiums(request.user)
    form = BookingFilterForm(request.GET or None, stadiums=stadiums)
    qs = Booking.objects.filter(stadium__owner=request.user).select_related("stadium", "player")
    if form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            q = data["q"].strip()
            qs = qs.filter(
                Q(reference__icontains=q) | Q(player__first_name__icontains=q) | Q(player__last_name__icontains=q)
                | Q(player__phone__icontains=q)
            )
        if data["stadium"]:
            qs = qs.filter(stadium=data["stadium"])
        if data["first_day"]:
            qs = qs.filter(start__gte=stats.local_midnight(data["first_day"]))
        if data["last_day"]:
            qs = qs.filter(start__lt=stats.local_midnight(data["last_day"] + timedelta(days=1)))

    tab = request.GET.get("show", "all")
    if tab not in dict(BOOKING_TABS):
        tab = "all"
    counts = {key: filter_by_tab(qs, key, now).count() for key, _ in BOOKING_TABS}
    listed = filter_by_tab(qs, tab, now)
    listed = listed.order_by("start") if tab in ("pending", "upcoming") else listed.order_by("-start")
    page = Paginator(listed, 25).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    tab_query = query.copy()
    tab_query.pop("show", None)
    return render(request, "owner/bookings.html", {
        "section": "bookings", "form": form, "tabs": BOOKING_TABS, "tab": tab, "counts": counts, "page": page,
        "query": query.urlencode(), "tab_query": tab_query.urlencode(),
    })


@owner_required
@require_POST
def booking_action(request, reference, action):
    booking = owned_booking(request, reference)
    reason = request.POST.get("reason", "")[:250]
    try:
        if action == "accept":
            accept_booking(booking, by=request.user)
            messages.success(request, f"قبلت الحجز {booking.reference}، وبلّغنا اللاعب.")
        elif action == "reject":
            reject_booking(booking, by=request.user, reason=reason)
            messages.info(request, f"رفضت الحجز {booking.reference}، والوقت رجع فاضي.")
        elif action in ("paid", "no_show"):
            record_attendance(booking, by=request.user, attendance=action)
            messages.success(request, f"سجلنا {booking.reference}: {booking.get_attendance_display()}.")
        elif action == "cancel":
            if not reason.strip():
                raise BookingError("اكتب سبب الإلغاء عشان يوصل لصاحب الحجز.")
            cancel_booking(booking, by=request.user, reason=reason)
            messages.info(request, f"انلغى الحجز {booking.reference}.")
        else:
            raise Http404
    except BookingError as error:
        messages.error(request, str(error))
    return redirect(safe_next(request, booking.get_absolute_url()))


# ---- Calendar ------------------------------------------------------------

def slot_state(slot):
    if slot["closure"]:
        return "closed"
    booking = slot["booking"]
    if booking:
        return "pending" if booking.is_pending else "booked"
    return "past" if slot["past"] else "free"


def calendar_day(stadium, day, now):
    slots = stadium.slots_for(day, now=now)
    for s in slots:
        s["state"] = slot_state(s)
    window = stadium.opening_window(day)
    cancelled = []
    if window:
        cancelled = list(
            stadium.bookings.filter(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED],
                                    start__gte=window[0], start__lt=window[1]).select_related("player")
        )
    return {
        "day": day, "slots": slots, "cancelled": cancelled, "closed_day": window is None,
        "booked": sum(1 for s in slots if s["state"] in ("booked", "pending")),
        "free": sum(1 for s in slots if s["state"] == "free"),
        "blocked": sum(1 for s in slots if s["state"] == "closed"),
    }


@owner_required
def calendar(request):
    stadiums = list(my_stadiums(request.user).prefetch_related("working_hours"))
    if not stadiums:
        return render(request, "owner/calendar.html", {"section": "calendar", "stadiums": []})
    stadium = next((s for s in stadiums if str(s.pk) == request.GET.get("stadium")), stadiums[0])
    view = request.GET.get("view", "week")
    if view not in ("day", "week", "month"):
        view = "week"
    now = timezone.now()
    today = timezone.localdate(now)
    day = parse_date(request.GET.get("date") or "") or today

    context = {"section": "calendar", "stadiums": stadiums, "stadium": stadium, "view": view, "day": day, "today": today}
    if view == "day":
        context["d"] = calendar_day(stadium, day, now)
        context["prev"], context["next"] = day - timedelta(days=1), day + timedelta(days=1)
        context["closures"] = stadium.closures.filter(end__gt=now).order_by("start")[:10]
        context["closure_form"] = ClosureForm(stadium=stadium, initial={"first_day": day, "all_day": False})
    elif view == "week":
        start = day - timedelta(days=(day.weekday() + 1) % 7)  # Sunday
        context["week"] = [calendar_day(stadium, start + timedelta(days=i), now) for i in range(7)]
        context["prev"], context["next"] = day - timedelta(days=7), day + timedelta(days=7)
    else:
        first = day.replace(day=1)
        last = stats.next_month(first) - timedelta(days=1)
        grid_start = first - timedelta(days=(first.weekday() + 1) % 7)
        cells = []
        d = grid_start
        while d <= last or len(cells) % 7:
            cells.append(calendar_day(stadium, d, now) | {"in_month": d.month == first.month})
            d += timedelta(days=1)
        context["weeks"] = [cells[i:i + 7] for i in range(0, len(cells), 7)]
        context["weekday_names"] = [name for _, name in WEEKDAYS]
        context["prev"], context["next"] = first - timedelta(days=1), last + timedelta(days=1)
    return render(request, "owner/calendar.html", context)


# ---- Customers -----------------------------------------------------------

@owner_required
def customers(request):
    q = request.GET.get("q", "").strip()
    sort = request.GET.get("sort", "spent")
    rows = stats.customers(request.user, q=q, sort=sort)
    page = Paginator(rows, 25).get_page(request.GET.get("page"))
    return render(request, "owner/customers.html", {
        "section": "customers", "page": page, "q": q, "sort": sort, "total": len(rows), "query": urlencode({"q": q, "sort": sort}),
    })


@owner_required
def customer_detail(request, pk):
    person = get_object_or_404(User.objects.select_related("profile"), pk=pk)
    history = Booking.objects.filter(stadium__owner=request.user, player=person).select_related("stadium").order_by("-start")
    if not history.exists():
        raise Http404  # owners only see people who booked at their stadiums
    summary = stats.summarize(history, timezone.now())
    return render(request, "owner/customer.html", {
        "section": "customers", "person": person, "summary": summary,
        "page": Paginator(history, 20).get_page(request.GET.get("page")),
    })


# ---- Financial reports ---------------------------------------------------

def bars_by_day(rows):
    return [{
        "label": r["day"].day, "title": date_format(r["day"], "l j F"), "value": r["value"], "count": r["count"], "height": r["height"],
        "current": r["day"] == timezone.localdate(),
    } for r in rows]


def bars_by_weekday(rows):
    return [{"label": r["name"], "title": r["name"], "value": r["value"], "height": r["height"], "top": r["top"]} for r in rows]


def bars_by_month(rows):
    return [{
        "label": date_format(r["month"], "M"), "title": date_format(r["month"], "F Y"), "value": r["value"],
        "count": r["count"], "height": r["height"], "current": r["current"],
    } for r in rows]


@owner_required
def reports(request):
    stadiums = my_stadiums(request.user)
    form = ReportFilterForm(request.GET or None, stadiums=stadiums)
    today = timezone.localdate()
    first, last, stadium = today.replace(day=1), today, None
    if form.is_bound and form.is_valid():
        first, last, stadium = form.cleaned_data["first_day"], form.cleaned_data["last_day"], form.cleaned_data["stadium"]
    elif not form.is_bound:
        form = ReportFilterForm(initial={"first_day": first, "last_day": last}, stadiums=stadiums)

    data = stats.report(request.user, first, last, stadium)
    if request.GET.get("export") == "csv":
        return export_csv(data["bookings"], first, last)
    data.update({"section": "reports", "form": form, "first": first, "last": last, "stadium": stadium,
                 "export_query": request.GET.urlencode()})
    data["day_bars"] = bars_by_day(data["series"]) if data["series"] else None
    data["month_bars"] = bars_by_month(data["months"])
    data["weekday_bars"] = bars_by_weekday(data["weekdays"])
    return render(request, "owner/reports.html", data)


def export_csv(bookings, first, last):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="taqseema-report-{first}-{last}.csv"'
    response.write("﻿")  # so Excel reads Arabic as UTF-8
    writer = csv.writer(response)
    writer.writerow(["رقم الحجز", "الملعب", "العميل", "الجوال", "التاريخ", "من", "إلى", "المبلغ (ر.س)", "الحالة", "الحضور والدفع"])
    for b in sorted(bookings, key=lambda b: b.start):
        start, end = timezone.localtime(b.start), timezone.localtime(b.end)
        writer.writerow([
            b.reference, b.stadium.name, str(b.player), b.player.phone or "", start.date().isoformat(),
            start.strftime("%H:%M"), end.strftime("%H:%M"), b.total_price, b.state_label, b.get_attendance_display(),
        ])
    return response


# ---- Reviews -------------------------------------------------------------

@owner_required
def reviews(request):
    stadiums = list(my_stadiums(request.user))
    stadium = next((s for s in stadiums if str(s.pk) == request.GET.get("stadium")), None)
    qs = Review.objects.filter(stadium__owner=request.user).select_related("stadium", "player", "booking")
    if stadium:
        qs = qs.filter(stadium=stadium)
    if request.GET.get("show") == "unanswered":
        qs = qs.filter(reply="")
    averages = qs.aggregate(
        count=Count("id"), overall=Avg("overall"), cleanliness=Avg("cleanliness"), pitch=Avg("pitch"), facilities=Avg("facilities"),
    )
    spread = {row["overall"]: row["n"] for row in qs.values("overall").annotate(n=Count("id"))}
    stars = [{"stars": n, "count": spread.get(n, 0), "share": stats.percent(spread.get(n, 0), averages["count"])} for n in range(5, 0, -1)]
    return render(request, "owner/reviews.html", {
        "section": "reviews", "stadiums": stadiums, "stadium": stadium, "averages": averages, "stars": stars,
        "page": Paginator(qs, 15).get_page(request.GET.get("page")), "show": request.GET.get("show", ""),
        "aspects": [("cleanliness", "النظافة"), ("pitch", "جودة الأرضية"), ("facilities", "الإضاءة والمرافق")],
    })


@owner_required
@require_POST
def review_reply(request, pk):
    review = get_object_or_404(Review.objects.select_related("stadium"), pk=pk)
    if review.stadium.owner != request.user and not (request.user.is_staff or request.user.is_superuser):
        raise Http404
    form = ReplyForm(request.POST, instance=review)
    if form.is_valid():
        reply_review(review, by=request.user, text=form.cleaned_data["reply"])
        messages.success(request, "انحفظ ردّك." if review.reply else "انحذف ردّك.")
    return redirect(safe_next(request, "owner:reviews"))


# ---- Settings ------------------------------------------------------------

@owner_required
def settings_view(request):
    profile = request.user.profile
    if request.method == "POST":
        user_form = UserUpdateForm(request.POST, instance=request.user, with_username=False)
        profile_form = ProfileUpdateForm(request.POST, request.FILES, instance=profile, player=False)
        notify_form = NotificationForm(request.POST, instance=profile)
        if user_form.is_valid() and profile_form.is_valid() and notify_form.is_valid():
            with transaction.atomic():
                user_form.save()
                profile_form.save()
                notify_form.save()
            messages.success(request, "انحفظت الإعدادات.")
            return redirect("owner:settings")
    else:
        user_form = UserUpdateForm(instance=request.user, with_username=False)
        profile_form = ProfileUpdateForm(instance=profile, player=False)
        notify_form = NotificationForm(instance=profile)
    return render(request, "owner/settings.html", {
        "section": "settings", "user_form": user_form, "profile_form": profile_form, "notify_form": notify_form,
    })
