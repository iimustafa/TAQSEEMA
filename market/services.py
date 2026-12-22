"""Marketplace rules: who can list, how a booking moves from request to completion, quotes, reviews and the links
to matches and tournaments. Every state change is locked, logged (RequestEvent) and announced after commit, so a
notification failure never undoes a booking."""
import io
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from notifications.models import Notification
from notifications.services import after_commit, notify

from .models import (
    CREW_CATEGORIES, BlockedDay, Category, Pricing, RequestEvent, Service, ServiceImage, ServiceOption, ServiceQuote,
    ServiceRequest, ServiceReview,
)

K = Notification.Kind.SERVICE
S = ServiceRequest.Status
MAX_IMAGES = 8
MAX_OPTIONS = 10
IMAGE_MAX_BYTES = 5 * 1024 * 1024


class MarketError(Exception):
    pass


# ---------------------------------------------------------------- who can list

def can_provide(user):
    """Service providers list anything; players with a crew profile list that kind of crew service."""
    if not user.is_authenticated or user.is_stadium_owner or user.is_scout or user.is_organizer:
        return False
    return user.is_provider or user.is_staff or user.pro_profiles.exists()


def allowed_categories(user):
    if not can_provide(user):
        return []
    if user.is_provider or user.is_staff:
        return list(Category.values)
    kinds = set(user.pro_profiles.values_list("kind", flat=True))
    return [c for c in Category.values if c in kinds]


def can_request(user):
    return user.is_authenticated and not user.is_stadium_owner and not user.is_scout


def crew_profile_for(user, category):
    if category not in CREW_CATEGORIES:
        return None
    return user.pro_profiles.filter(kind=category).first()


# ---------------------------------------------------------------- listings

LISTING_MOVES = {
    Service.Status.DRAFT: (Service.Status.PUBLISHED, Service.Status.ARCHIVED),
    Service.Status.PUBLISHED: (Service.Status.PAUSED, Service.Status.ARCHIVED),
    Service.Status.PAUSED: (Service.Status.PUBLISHED, Service.Status.ARCHIVED),
    Service.Status.ARCHIVED: (Service.Status.DRAFT,),
}
LISTING_LABELS = {"published": "انشر", "paused": "أوقف مؤقتًا", "archived": "أرشف", "draft": "رجّعها مسودة"}


def save_listing(service, *, by):
    """Final checks before a listing (from ServiceForm) is stored."""
    if service.pk and service.provider_id != by.pk:
        raise MarketError("هالخدمة مو لك.")
    if service.category not in allowed_categories(by):
        raise MarketError("ما تقدر تعرض هالنوع من الخدمات. سوّ ملفك في طاقم المباريات أول.")
    service.provider = by
    service.pro_profile = crew_profile_for(by, service.category)
    if service.pricing == Pricing.QUOTE:
        service.price = None
    elif service.price is None:
        raise MarketError("حدد السعر، أو اختر «حسب الطلب».")
    service.save()
    return service


def set_listing_status(service, *, by, to):
    if service.provider_id != by.pk:
        raise MarketError("هالخدمة مو لك.")
    if to not in LISTING_MOVES.get(service.status, ()):
        raise MarketError("ما تقدر تغيّر حالة الخدمة لهالحالة.")
    service.status = to
    service.save(update_fields=["status", "updated_at"])
    return service


def add_image(service, *, by, upload, caption=""):
    if service.provider_id != by.pk:
        raise MarketError("هالخدمة مو لك.")
    if service.images.count() >= MAX_IMAGES:
        raise MarketError(f"الحد {MAX_IMAGES} صور لكل خدمة.")
    if upload.size > IMAGE_MAX_BYTES:
        raise MarketError("الصورة أكبر من ٥ ميجا.")
    try:
        probe = Image.open(upload)
        probe.verify()
        upload.seek(0)
        image = Image.open(upload)
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise MarketError("الملف مو صورة صالحة.") from error
    if image.format not in ("JPEG", "PNG", "WEBP"):
        raise MarketError("استخدم صور JPG أو PNG أو WEBP.")
    image = image.convert("RGB")
    image.thumbnail((1800, 1800))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85, optimize=True)  # re-encoding drops EXIF (location, camera) data
    item = ServiceImage(service=service, caption=caption.strip()[:120], order=service.images.count())
    item.image.save("sample.jpg", ContentFile(out.getvalue()), save=True)
    return item


def remove_image(item, *, by):
    if item.service.provider_id != by.pk:
        raise MarketError("هالصورة مو لك.")
    item.image.delete(save=False)
    item.delete()


def add_option(service, *, by, name, price=None):
    if service.provider_id != by.pk:
        raise MarketError("هالخدمة مو لك.")
    name = " ".join((name or "").split())[:80]
    if not name:
        raise MarketError("اكتب اسم الإضافة.")
    if service.options.filter(is_active=True).count() >= MAX_OPTIONS:
        raise MarketError(f"الحد {MAX_OPTIONS} إضافات.")
    if price is not None and price < 0:
        raise MarketError("السعر ما يكون بالسالب.")
    return ServiceOption.objects.create(service=service, name=name, price=price)


def remove_option(option, *, by):
    if option.service.provider_id != by.pk:
        raise MarketError("هالإضافة مو لك.")
    option.is_active = False  # kept for the requests that already chose it
    option.save(update_fields=["is_active"])


def block_day(*, by, day, note=""):
    if day < timezone.localdate():
        raise MarketError("اختر يوم جاي.")
    BlockedDay.objects.get_or_create(provider=by, day=day, defaults={"note": note.strip()[:80]})


# ---------------------------------------------------------------- ratings

def rating_for(*, service=None, provider=None):
    reviews = ServiceReview.objects.filter(is_hidden=False)
    reviews = reviews.filter(service=service) if service is not None else reviews.filter(provider=provider)
    data = reviews.aggregate(avg=Avg("rating"), n=Count("pk"))
    return (round(data["avg"], 1) if data["avg"] else None), data["n"]


def completed_count(provider):
    return ServiceRequest.objects.filter(service__provider=provider, status=S.COMPLETED).count()


# ---------------------------------------------------------------- requests

def estimate(service, options):
    """A price only when every part of it is known; otherwise the provider quotes."""
    if service.price is None:
        return None
    extras = [o.price for o in options]
    if any(p is None for p in extras):
        return None
    return service.price + sum(extras, Decimal("0"))


def _log(item, by, action, from_status="", note=""):
    RequestEvent.objects.create(request=item, by=by, action=action, from_status=from_status, to_status=item.status,
                                note=(note or "")[:400])


def _overlapping(provider_id, start, end, exclude_pk=None):
    """Booked work of this provider that overlaps [start, end)."""
    day_from, day_to = (start - timedelta(days=1)).date(), end.date()
    booked = (ServiceRequest.objects.filter(service__provider_id=provider_id, status__in=ServiceRequest.BOOKED,
                                            needed_on__range=(day_from, day_to))
              .exclude(pk=exclude_pk).select_related("service"))
    return [b for b in booked if b.service.is_exclusive and b.starts_at < end and start < b.ends_at]


def _check_free(item):
    if item.service.is_exclusive and _overlapping(item.service.provider_id, item.starts_at, item.ends_at, exclude_pk=item.pk):
        raise MarketError("مقدم الخدمة عنده حجز مؤكد بنفس الوقت.")


def _check_day(service, day, start_time, now):
    today = timezone.localdate(now)
    if day < today:
        raise MarketError("اختر تاريخ جاي.")
    if start_time and day == today and start_time <= timezone.localtime(now).time():
        raise MarketError("الوقت فات، اختر وقت جاي.")
    if not service.works_on(day):
        raise MarketError(f"مقدم الخدمة ما يشتغل هاليوم. أيامه: {'، '.join(service.available_days_display())}.")
    if BlockedDay.objects.filter(provider_id=service.provider_id, day=day).exists():
        raise MarketError("مقدم الخدمة مو متاح هاليوم، اختر يوم ثاني.")


def place_request(service, *, by, needed_on, details, start_time=None, duration_minutes=None, location="",
                  options=(), match=None, tournament=None, design=None, now=None):
    now = now or timezone.now()
    if not can_request(by):
        raise MarketError("حسابك ما يطلب خدمات.")
    if by.pk == service.provider_id:
        raise MarketError("ما تقدر تطلب خدمتك أنت.")
    if not service.is_active:
        raise MarketError("هالخدمة موقفة حاليًا.")
    _check_day(service, needed_on, start_time, now)
    options = list(options)
    if any(o.service_id != service.pk or not o.is_active for o in options):
        raise MarketError("اختر من إضافات هالخدمة بس.")
    if match is not None and match.organizer_id != by.pk:
        raise MarketError("تقدر تربط الطلب بمباراة أنت منظمها بس.")
    if tournament is not None:
        if tournament.organizer_id != by.pk:
            raise MarketError("تقدر تربط الطلب ببطولة أنت منظمها بس.")
        if tournament.is_over:
            raise MarketError("البطولة خلصت أو انلغت.")
    snap = None
    if design is not None:
        from kits.services import can_edit, snapshot

        if service.category != Category.KIT_DESIGNER:
            raise MarketError("التصميم يترسل لمصممي الأطقم بس.")
        if not can_edit(by, design):
            raise MarketError("تقدر ترسل تصاميمك أنت بس.")
        snap = snapshot(design)
    day_ago = now - timedelta(days=1)
    if settings.MARKET_REQUESTS_PER_DAY and ServiceRequest.objects.filter(
            requester=by, created_at__gte=day_ago).count() >= settings.MARKET_REQUESTS_PER_DAY:
        raise MarketError("وصلت حد الطلبات اليوم، جرّب بكرة.")
    with transaction.atomic():
        if ServiceRequest.objects.select_for_update().filter(service=service, requester=by, needed_on=needed_on,
                                                             status__in=ServiceRequest.OPEN).exists():
            raise MarketError("عندك طلب مفتوح على نفس الخدمة بنفس اليوم.")
        item = ServiceRequest(service=service, requester=by, needed_on=needed_on, start_time=start_time,
                              duration_minutes=duration_minutes or service.duration_minutes, location=location.strip()[:160],
                              match=match, tournament=tournament, design=design, design_snapshot=snap,
                              details=details.strip()[:800], estimated_price=estimate(service, options))
        if item.start_time and service.is_exclusive and _overlapping(service.provider_id, item.starts_at, item.ends_at):
            raise MarketError("مقدم الخدمة عنده حجز مؤكد بنفس الوقت، اختر وقت ثاني.")
        item.save()
        item.options.set(options)
        _log(item, by, "created")
    after_commit(lambda: _announce_new(item))
    return item


def _facts(item):
    rows = [("الخدمة", item.service), ("الطالب", item.requester), ("اليوم", f"{item.needed_on:%Y-%m-%d}"),
            ("الساعة", item.start_time.strftime("%H:%M") if item.start_time else ""), ("المكان", item.location),
            ("المباراة", item.match.display_title if item.match else ""), ("البطولة", item.tournament or ""),
            ("التصميم", item.design.name if item.design else ""),
            ("السعر التقديري", f"{item.estimated_price.normalize():f} ر.س" if item.estimated_price is not None else "حسب العرض"),
            ("التفاصيل", item.details)]
    return [row for row in rows if row[1]]


def _announce_new(item):
    url = item.get_absolute_url()
    service = item.service
    if item.design_id:
        title = "جاك طلب تصميم طقم جديد 🎨"
    elif service.needs_quote:
        title = "جاك طلب عرض سعر جديد 👀"
    else:
        title = "جاك طلب جديد، شوف التفاصيل 👀"
    notify(service.provider, K, title, f"{item.requester} يبي «{service}» يوم {item.needed_on:%Y-%m-%d}.", url,
           key=f"market-request-{item.pk}", event="market.request_new", details=_facts(item),
           email=(f"طلب جديد على {service}", [f"{item.requester} طلب خدمتك ليوم {item.needed_on:%Y-%m-%d}.", item.details[:300]],
                  "رد على الطلب"))
    notify(item.requester, K, "وصل طلبك لمقدم الخدمة ✉️", f"«{service}» يوم {item.needed_on:%Y-%m-%d}. بنعلمك أول ما يرد.", url,
           key=f"market-request-{item.pk}-received", event="market.request_received")


# Which actions each side can take from each status.
PROVIDER_ACTIONS = {
    S.PENDING: ("accept", "quote", "decline", "revision"),
    S.QUOTED: ("quote",),
    S.ACCEPTED: ("cancel",),
    S.CONFIRMED: ("start", "complete", "cancel"),
    S.IN_PROGRESS: ("complete",),
}
REQUESTER_ACTIONS = {
    S.PENDING: ("cancel", "resend_design"),
    S.QUOTED: ("accept_quote", "reject_quote", "cancel"),
    S.ACCEPTED: ("confirm", "cancel"),
    S.CONFIRMED: ("cancel",),
}
ACTION_LABELS = {
    "accept": "اقبل بالسعر المعروض", "quote": "أرسل عرض سعر", "decline": "اعتذر", "revision": "اطلب تعديل على التصميم",
    "start": "بدأت الشغل", "complete": "خلص الشغل", "cancel": "ألغِ الحجز", "accept_quote": "اقبل العرض وأكّد",
    "reject_quote": "ارفض العرض", "confirm": "أكّد الحجز", "resend_design": "أرسل التصميم المعدّل",
}
LOG_ACTIONS = {"accept_quote": "quote_accepted", "reject_quote": "quote_rejected", "confirm": "confirmed", "accept": "accepted",
               "decline": "declined", "quote": "quoted", "start": "started", "complete": "completed", "cancel": "cancelled",
               "revision": "revision", "resend_design": "design_sent"}


def side(user, item):
    if user.pk == item.service.provider_id:
        return "provider"
    if user.pk == item.requester_id:
        return "requester"
    return None


def actions(user, item, now=None):
    now = now or timezone.now()
    who = side(user, item)
    table = PROVIDER_ACTIONS if who == "provider" else REQUESTER_ACTIONS if who == "requester" else {}
    shown = []
    for action in table.get(item.status, ()):
        if action == "accept" and item.estimated_price is None:
            continue  # nothing to accept at: the provider must quote
        if action in ("revision", "resend_design") and not item.design_id:
            continue
        if action == "start" and timezone.localdate(now) < item.needed_on:
            continue
        if action == "complete" and now < item.starts_at:
            continue
        if action == "cancel" and who == "requester" and item.status == S.CONFIRMED and (
                item.starts_at - now < timedelta(hours=settings.MARKET_CANCEL_HOURS)):
            continue
        shown.append((action, ACTION_LABELS[action]))
    return shown


def act(user, item, action, *, note="", price=None, proposed_day=None, proposed_time=None, now=None):
    """Run one action from actions(). Locks the request, re-checks everything, logs it and notifies after commit."""
    now = now or timezone.now()
    note = (note or "").strip()[:400]
    with transaction.atomic():
        item = ServiceRequest.objects.select_for_update(of=("self",)).select_related(
            "service__provider", "requester", "design").get(pk=item.pk)
        if action not in dict(actions(user, item, now)):
            raise MarketError("ما تقدر تسوي هالشي على الطلب الحين.")
        before = item.status
        if action == "accept":
            _check_free(item)
            item.status, item.agreed_price = S.ACCEPTED, item.estimated_price
            item.provider_note = note[:300]
        elif action == "quote":
            if price is None or price < 0:
                raise MarketError("اكتب السعر.")
            if proposed_day is not None:
                _check_day(item.service, proposed_day, proposed_time, now)
            item.quotes.filter(status=ServiceQuote.Status.SENT).update(status=ServiceQuote.Status.WITHDRAWN, answered_at=now)
            ServiceQuote.objects.create(request=item, price=price, proposed_day=proposed_day, proposed_time=proposed_time, note=note)
            item.status = S.QUOTED
        elif action == "decline":
            item.status, item.provider_note = S.DECLINED, note[:300]
        elif action == "revision":
            if not note:
                raise MarketError("اكتب وش التعديل المطلوب.")
            item.provider_note = note[:300]
        elif action == "resend_design":
            from kits.services import snapshot

            if item.design is None:
                raise MarketError("التصميم انحذف.")
            item.design_snapshot = snapshot(item.design)
        elif action == "accept_quote":
            quote = item.quotes.filter(status=ServiceQuote.Status.SENT).first()
            if quote is None:
                raise MarketError("ما فيه عرض تقبله.")
            if quote.proposed_day:
                item.needed_on = quote.proposed_day
                item.start_time = quote.proposed_time or item.start_time
                _check_day(item.service, item.needed_on, item.start_time, now)
            _check_free(item)
            quote.status, quote.answered_at = ServiceQuote.Status.ACCEPTED, now
            quote.save(update_fields=["status", "answered_at"])
            item.agreed_price, item.status = quote.price, S.CONFIRMED
        elif action == "reject_quote":
            item.quotes.filter(status=ServiceQuote.Status.SENT).update(status=ServiceQuote.Status.REJECTED, answered_at=now)
            item.status = S.PENDING
        elif action == "confirm":
            _check_free(item)
            item.status = S.CONFIRMED
        elif action == "start":
            item.status = S.IN_PROGRESS
        elif action == "complete":
            item.status = S.COMPLETED
        elif action == "cancel":
            item.status, item.cancelled_by, item.cancel_reason = S.CANCELLED, user, note[:300]
        item.save()
        _log(item, user, LOG_ACTIONS[action], before, note)
        step = item.events.count()
    after_commit(lambda: _announce(user, item, action, note, step))
    return item


def _announce(user, item, action, note, step):
    url = item.get_absolute_url()
    service, provider, requester = item.service, item.service.provider, item.requester
    name = f"«{service}»"
    when = f"يوم {item.needed_on:%Y-%m-%d}" + (f" الساعة {item.start_time:%H:%M}" if item.start_time else "")
    key = f"market-request-{item.pk}-{step}"
    if action == "accept":
        notify(requester, K, "كفو! مقدم الخدمة قبل طلبك ✅", f"{name} {when}. أكّد الحجز عشان يثبت.", url, key=key, event="market.accepted")
    elif action == "quote":
        quote = item.quotes.first()
        title = "وصلك عرض تصميم 🎨" if item.design_id else "وصلك عرض سعر 💬"
        body = f"{name}: {quote.price.normalize():f} ر.س." + (f" يقترح يوم {quote.proposed_day:%Y-%m-%d}." if quote.proposed_day else "")
        notify(requester, K, title, body, url, key=key, event="market.quote")
    elif action == "decline":
        notify(requester, K, "طلبك ما انقبل هالمرة", f"{name} {when}." + (f" الملاحظة: {note}" if note else ""), url, key=key,
               event="market.declined")
    elif action == "revision":
        notify(requester, K, "المصمم يبي تعديل على التصميم ✏️", f"{name}: {note}", url, key=key, event="market.revision")
    elif action == "resend_design":
        notify(provider, K, "التصميم وصلك بعد التعديل 🎨", f"{requester} عدّل تصميمه على {name}.", url, key=key, event="market.design_sent")
    elif action == "accept_quote":
        notify(provider, K, "العميل قبل عرضك، الحجز مؤكد ✅", f"{name} {when} بـ{item.agreed_price.normalize():f} ر.س.", url, key=key,
               event="market.quote_accepted")
    elif action == "reject_quote":
        notify(provider, K, "العميل ما قبل العرض", f"{name}. تقدر ترسل عرض ثاني.", url, key=key, event="market.quote_rejected")
    elif action == "confirm":
        notify(provider, K, "الحجز انأكد ✅", f"{requester} أكّد {name} {when}.", url, key=key, event="market.confirmed")
    elif action == "start":
        notify(requester, K, "بدأ تنفيذ خدمتك ⏱", f"{name}.", url, key=key, event="market.started")
    elif action == "complete":
        notify(requester, K, "خلصت الخدمة، كيف كانت؟ ⭐", f"{name}. قيّم التجربة بدقيقة.", url, key=key, event="market.completed")
    elif action == "cancel":
        other = requester if user.pk == provider.pk else provider
        notify(other, K, "الحجز انلغى", f"{name} {when}." + (f" السبب: {item.cancel_reason}" if item.cancel_reason else ""), url,
               key=key, event="market.cancelled")


# ---------------------------------------------------------------- reviews

def add_review(user, item, *, rating, comment="", quality=None, punctuality=None, communication=None):
    if user.pk != item.requester_id:
        raise MarketError("التقييم لطالب الخدمة بس.")
    if user.pk == item.service.provider_id:
        raise MarketError("ما تقدر تقيّم نفسك.")
    if item.status != S.COMPLETED:
        raise MarketError("تقدر تقيّم بعد ما تكتمل الخدمة.")
    scores = [rating, quality, punctuality, communication]
    if rating is None or any(s is not None and not 1 <= int(s) <= 5 for s in scores):
        raise MarketError("التقييم من ١ إلى ٥.")
    try:
        with transaction.atomic():
            review = ServiceReview.objects.create(
                request=item, service=item.service, provider=item.service.provider, reviewer=user, rating=int(rating),
                quality=quality, punctuality=punctuality, communication=communication, comment=(comment or "").strip()[:800])
    except IntegrityError as error:
        raise MarketError("قيّمت هالخدمة من قبل.") from error
    after_commit(lambda: notify(item.service.provider, K, "جاك تقييم جديد ⭐", f"{review.rating} من ٥ على «{item.service}».",
                                item.get_absolute_url(), key=f"market-review-{review.pk}", event="market.review"))
    return review


def respond_review(user, review, text):
    if user.pk != review.provider_id:
        raise MarketError("الرد لصاحب الخدمة بس.")
    review.response = (text or "").strip()[:500]
    review.save(update_fields=["response"])
    return review


def report_review(user, review, reason):
    if user.pk != review.provider_id:
        raise MarketError("البلاغ لصاحب الخدمة بس.")
    if review.reported_at:
        raise MarketError("بلّغت عن هالتقييم من قبل.")
    review.report_reason, review.reported_at = (reason or "").strip()[:300], timezone.now()
    review.save(update_fields=["report_reason", "reported_at"])
    from notifications import routing
    from notifications.services import notify_many

    after_commit(lambda: notify_many(routing.admins(), Notification.Kind.ADMIN, "بلاغ على تقييم خدمة", review.report_reason or "بدون سبب",
                                     f"/admin/market/servicereview/{review.pk}/change/", key=f"market-review-report-{review.pk}"))


# ---------------------------------------------------------------- matches and tournaments

def _event_filter(match, tournament):
    if match is not None:
        return Q(match=match), f"المباراة «{match.display_title}»"
    return Q(tournament=tournament), f"البطولة «{tournament}»"


def event_cancelled(*, match=None, tournament=None, reason=""):
    """A match or tournament was cancelled: its open bookings (and crew requests) are cancelled and both sides told."""
    from professionals.models import ProRequest

    q, what = _event_filter(match, tournament)
    with transaction.atomic():
        items = list(ServiceRequest.objects.select_for_update().filter(q, status__in=ServiceRequest.OPEN)
                     .select_related("service__provider", "requester"))
        crew = list(ProRequest.objects.select_for_update().filter(q, status__in=(ProRequest.Status.PENDING, ProRequest.Status.ACCEPTED))
                    .select_related("profile__user", "requester"))
        for item in items:
            before = item.status
            item.status, item.cancel_reason = S.CANCELLED, f"انلغت {what}"[:300]
            item.save(update_fields=["status", "cancel_reason", "updated_at"])
            _log(item, None, "event_cancelled", before, reason)
        for job in crew:
            job.status, job.cancel_reason = ProRequest.Status.CANCELLED, f"انلغت {what}"[:300]
            job.save(update_fields=["status", "cancel_reason"])

    def announce():
        for item in items:
            notify(item.service.provider, K, "انلغى حجز بسبب إلغاء الفعالية", f"«{item.service}»: انلغت {what}.", item.get_absolute_url(),
                   key=f"market-request-{item.pk}-event-cancelled", event="market.event_cancelled")
        for job in crew:
            notify(job.profile.user, Notification.Kind.PRO, "انلغى طلبك بسبب إلغاء الفعالية",
                   f"{job.get_service_type_display()}: انلغت {what}.", job.get_absolute_url(),
                   key=f"pro-request-{job.pk}-event-cancelled", event="pro.request_cancelled")
    after_commit(announce)
    return len(items) + len(crew)


def event_changed(*, tournament=None, match=None, note=""):
    """Dates or venue of an event changed: tell the providers who are booked for it."""
    from professionals.models import ProRequest

    q, what = _event_filter(match, tournament)
    items = list(ServiceRequest.objects.filter(q, status__in=ServiceRequest.OPEN).select_related("service__provider"))
    crew = list(ProRequest.objects.filter(q, status__in=(ProRequest.Status.PENDING, ProRequest.Status.ACCEPTED))
                .select_related("profile__user"))
    stamp = timezone.now().strftime("%Y%m%d%H%M%S")
    for item in items:
        _log(item, None, "event_changed", item.status, note)

    def announce():
        for item in items:
            notify(item.service.provider, K, "تغيّر موعد فعالية أنت محجوز لها 📅", f"{what}: {note}".strip(), item.get_absolute_url(),
                   key=f"market-request-{item.pk}-changed-{stamp}", event="market.event_changed")
        for job in crew:
            notify(job.profile.user, Notification.Kind.PRO, "تغيّر موعد فعالية أنت مطلوب لها 📅", f"{what}: {note}".strip(),
                   job.get_absolute_url(), key=f"pro-request-{job.pk}-changed-{stamp}", event="pro.event_changed")
    after_commit(announce)
    return len(items) + len(crew)


# ---------------------------------------------------------------- reminders

def send_reminders(now=None):
    """A day before each confirmed booking, remind both sides once."""
    now = now or timezone.now()
    due = ServiceRequest.objects.filter(status=S.CONFIRMED, reminded_at__isnull=True,
                                        needed_on__range=(timezone.localdate(now), timezone.localdate(now + timedelta(hours=24))))
    sent = 0
    for item in due.select_related("service__provider", "requester"):
        if not now <= item.starts_at <= now + timedelta(hours=24):
            continue
        when = f"{item.needed_on:%Y-%m-%d}" + (f" الساعة {item.start_time:%H:%M}" if item.start_time else "")
        for person, title in ((item.service.provider, "تذكير: عندك شغل بكرة ⏰"), (item.requester, "تذكير: خدمتك بكرة ⏰")):
            notify(person, K, title, f"«{item.service}» {when}.", item.get_absolute_url(), key=f"market-reminder-{item.pk}-{person.pk}",
                   event="market.reminder")
        ServiceRequest.objects.filter(pk=item.pk).update(reminded_at=now)
        sent += 1
    return sent


def move(request, *, by, to, note=""):
    """Older entry point (status names): maps onto act()."""
    mapping = {S.ACCEPTED: "accept", S.DECLINED: "decline", S.COMPLETED: "complete", S.CANCELLED: "cancel", S.CONFIRMED: "confirm"}
    if side(by, request) is None:
        raise MarketError("هالطلب مو لك.")
    if to not in mapping:
        raise MarketError("ما تقدر تغيّر الطلب لهالحالة الحين.")
    return act(by, request, mapping[to], note=note)
