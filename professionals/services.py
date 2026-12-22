"""Business rules for professional profiles, portfolios, recordings, hiring and reviews.

Every state change runs in a transaction; notifications go through notifications.notify, which sends after commit.
"""
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Max, Q
from django.utils import timezone

from notifications import routing
from notifications.models import Notification
from notifications.services import notify, notify_many

from . import jobs, media, policy
from .models import (
    SERVICE_TYPES, Assessment, Kind, PortfolioItem, ProfessionalProfile, ProRequest, ProReview, Recording,
)


class ProError(Exception):
    pass


K = Notification.Kind.PRO


# ---------------------------------------------------------------- profiles

def save_profile(profile, user):
    if not policy.can_have_profile(user):
        raise ProError("هالحساب ما يقدر يسوي ملف احترافي.")
    if profile.is_published and not policy.can_publish(user):
        profile.is_published = False
        profile.save()
        raise ProError("ملفك انحفظ بس ما ينشر: النشر لمن عمره ١٨ وأكثر حسب تاريخ ميلادك في ملفك الشخصي.")
    try:
        profile.save()
    except IntegrityError as error:
        raise ProError("عندك ملف من هالنوع من قبل.") from error
    return profile


def rating(profile):
    data = profile.reviews.filter(is_hidden=False).aggregate(avg=Avg("rating"), count=Count("pk"))
    return (round(data["avg"], 1) if data["avg"] is not None else None), data["count"]


def completed_jobs(profile):
    return profile.requests.filter(status=ProRequest.Status.COMPLETED).count()


# ---------------------------------------------------------------- photographers

def add_photos(profile, files, *, album=None, category=None):
    """Validate every file first; save none if one is bad. Returns the new items."""
    if profile.kind != Kind.PHOTOGRAPHER:
        raise ProError("المعرض للمصورين بس.")
    files = list(files)
    if not files:
        raise ProError("اختر صورة وحدة على الأقل.")
    if len(files) > settings.PRO_PHOTOS_PER_UPLOAD:
        raise ProError(f"ارفع لين {settings.PRO_PHOTOS_PER_UPLOAD} صور في المرة.")
    for upload in files:
        try:
            media.check_photo(upload)
        except ValidationError as error:
            raise ProError(error.messages[0]) from error
    start = (profile.items.aggregate(top=Max("order"))["top"] or 0) + 1
    label = f"{profile.display_name} · تقسيمة"
    items = []
    with transaction.atomic():
        for i, upload in enumerate(files):
            item = PortfolioItem(profile=profile, album=album, category=category, order=start + i,
                                 title=upload.name.rsplit(".", 1)[0][:90])
            item.original.save(upload.name, upload, save=False)
            item.save()
            media.make_derivatives(item, label)
            items.append(item)
    return items


def verified_event(item):
    """A photo counts as official Taqseema event work only if the photographer was hired for that event and finished."""
    target = item.match_id or item.tournament_id or (item.album and (item.album.match_id or item.album.tournament_id))
    if not target:
        return False
    match_id = item.match_id or (item.album.match_id if item.album else None)
    tournament_id = item.tournament_id or (item.album.tournament_id if item.album else None)
    jobs_done = ProRequest.objects.filter(profile=item.profile, status=ProRequest.Status.COMPLETED)
    return jobs_done.filter(Q(match_id=match_id) if match_id else Q(tournament_id=tournament_id)).exists()


def move_item(item, direction):
    siblings = list(item.profile.items.filter(is_archived=False).order_by("order", "-created_at"))
    index = siblings.index(item)
    other = index - 1 if direction == "up" else index + 1
    if 0 <= other < len(siblings):
        siblings[index], siblings[other] = siblings[other], siblings[index]
        with transaction.atomic():
            for position, row in enumerate(siblings):
                if row.order != position:
                    PortfolioItem.objects.filter(pk=row.pk).update(order=position)


def feature_item(item):
    with transaction.atomic():
        item.profile.items.filter(is_featured=True).exclude(pk=item.pk).update(is_featured=False)
        item.is_featured = True
        item.save(update_fields=["is_featured"])


def delete_item(item):
    """Remove a photo and its files for good."""
    for field in (item.original, item.preview, item.thumb):
        if field:
            field.delete(save=False)
    item.delete()


# ---------------------------------------------------------------- commentators

def save_recording(user, upload, *, test=None, offset=0.0, client_duration=None, title="", consent=False):
    if not policy.can_train(user):
        raise ProError("هالحساب ما يقدر يسجل في أكاديمية التعليق.")
    if not consent:
        raise ProError("لازم توافق على طريقة استخدام تسجيلك قبل الرفع.")
    if test is not None and not test.is_ready:
        raise ProError("هالاختبار مو متاح.")
    if test is not None:
        hour_ago = timezone.now() - timedelta(hours=1)
        recent = Assessment.objects.filter(recording__user=user, created_at__gte=hour_ago).count()
        if settings.PRO_ASSESSMENTS_PER_HOUR and recent >= settings.PRO_ASSESSMENTS_PER_HOUR:
            raise ProError("وصلت حد التقييمات في الساعة. ارتاح شوي وارجع.")
    try:
        mime = media.check_audio(upload)
    except ValidationError as error:
        raise ProError(error.messages[0]) from error
    with transaction.atomic():
        recording = Recording(user=user, test=test, mime=mime, size=upload.size, title=title[:90],
                              video_offset=max(0.0, min(float(offset or 0), 30.0)), consent_at=timezone.now())
        recording.audio.save(upload.name or "recording.webm", upload, save=False)
        duration = media.probe_duration(recording.audio.path) or client_duration or 0
        recording.duration = round(float(duration), 2)
        problem = _duration_problem(recording.duration, test)
        if problem:
            recording.audio.delete(save=False)
            raise ProError(problem)
        recording.save()
        if test is not None:
            assessment = Assessment.objects.create(recording=recording, test=test)
            jobs.later(jobs.assess, assessment.pk)
    return recording


def _duration_problem(duration, test):
    if duration and duration < 3:
        return "التسجيل أقصر من ٣ ثواني."
    if test is None:
        limit = settings.PRO_FREE_SAMPLE_MAX_SECONDS
        if duration > limit:
            return f"العينة الحرة لين {limit // 60} دقايق."
        return None
    if duration and duration < test.video_duration * 0.5:
        return "التسجيل أقصر من نص مدة الفيديو. علّق على المقطع كامل."
    if duration > test.video_duration + 30:
        return "التسجيل أطول من الفيديو بكثير. سجّل وانت تتابع المقطع."
    return None


def delete_recording(recording):
    recording.audio.delete(save=False)
    recording.delete()


def request_review(user, obj, reason):
    """The owner says an automated result looks wrong: staff take a look."""
    if obj.review == "requested":
        raise ProError("طلبت مراجعة من قبل.")
    obj.review, obj.review_reason = "requested", reason.strip()[:400]
    obj.save(update_fields=["review", "review_reason"])
    model = obj._meta.model_name
    notify_many(routing.admins(), Notification.Kind.ADMIN, "طلب مراجعة تقييم آلي", f"{user}: {obj.review_reason or 'بدون سبب'}",
                f"/admin/professionals/{model}/{obj.pk}/change/", key=f"review-{model}-{obj.pk}")


# ---------------------------------------------------------------- hiring

def create_request(user, profile, *, service_type, starts_at, description, ends_at=None, venue="", match=None,
                   tournament=None, agreed_price=None, requester_contact=""):
    if not policy.can_hire(user, profile):
        raise ProError("ما تقدر ترسل طلب لهالشخص.")
    if service_type not in SERVICE_TYPES[profile.kind]:
        raise ProError("نوع الخدمة ما يناسب هالشخص.")
    if starts_at <= timezone.now():
        raise ProError("اختر موعد جاي.")
    if ends_at and ends_at <= starts_at:
        raise ProError("وقت النهاية لازم بعد البداية.")
    if match is not None and match.organizer_id != user.pk:
        raise ProError("تقدر تربط الطلب بمباراة أنت منظمها بس.")
    if tournament is not None and tournament.organizer_id != user.pk:
        raise ProError("تقدر تربط الطلب ببطولة أنت منظمها بس.")
    day_ago = timezone.now() - timedelta(days=1)
    if settings.PRO_REQUESTS_PER_DAY and ProRequest.objects.filter(requester=user, created_at__gte=day_ago).count() >= settings.PRO_REQUESTS_PER_DAY:
        raise ProError("وصلت حد الطلبات اليوم.")
    if ProRequest.objects.filter(profile=profile, requester=user, starts_at=starts_at, status=ProRequest.Status.PENDING).exists():
        raise ProError("أرسلت نفس الطلب من قبل، استنى رده.")
    with transaction.atomic():
        item = ProRequest.objects.create(
            profile=profile, requester=user, service_type=service_type, starts_at=starts_at, ends_at=ends_at, venue=venue[:160],
            description=description.strip(), match=match, tournament=tournament, agreed_price=agreed_price,
            requester_contact=requester_contact.strip()[:160],
        )
    notify(profile.user, K, f"جاك طلب جديد، {user} يبيك {item.get_service_type_display()} 👀",
           f"يوم {_when(item.starts_at)}{f' في {item.venue}' if item.venue else ''}.", item.get_absolute_url(),
           key=f"pro-request-{item.pk}", event="pro.request_new", details=_facts(item))
    return item


def _when(moment):
    from matches.services import when

    class _At:
        start = moment
    return when(_At)


def _facts(item, *extra):
    rows = [("الخدمة", item.get_service_type_display()), ("الطالب", item.requester), ("الموعد", _when(item.starts_at)),
            ("المكان", item.venue), ("المباراة", item.match.display_title if item.match else ""),
            ("البطولة", item.tournament or ""),
            ("السعر المتفق عليه", f"{item.agreed_price.normalize():f} ر.س" if item.agreed_price is not None else ""),
            ("التفاصيل", item.description)]
    return rows + [row for row in extra if row and row[1]]


MOVES = {
    # (who, from): allowed targets
    ("pro", ProRequest.Status.PENDING): (ProRequest.Status.ACCEPTED, ProRequest.Status.DECLINED),
    ("pro", ProRequest.Status.ACCEPTED): (ProRequest.Status.COMPLETED, ProRequest.Status.CANCELLED),
    ("requester", ProRequest.Status.PENDING): (ProRequest.Status.CANCELLED,),
    ("requester", ProRequest.Status.ACCEPTED): (ProRequest.Status.CANCELLED, ProRequest.Status.COMPLETED),
}
LABELS = {
    ProRequest.Status.ACCEPTED: "اقبل", ProRequest.Status.DECLINED: "اعتذر",
    ProRequest.Status.COMPLETED: "تم العمل", ProRequest.Status.CANCELLED: "ألغِ الطلب",
}


def side(user, item):
    if user.pk == item.profile.user_id:
        return "pro"
    if user.pk == item.requester_id:
        return "requester"
    return None


def actions(user, item):
    who = side(user, item)
    allowed = MOVES.get((who, item.status), ())
    now = timezone.now()
    shown = []
    for to in allowed:
        if to == ProRequest.Status.COMPLETED and item.starts_at > now:
            continue  # the job hasn't happened yet
        if to == ProRequest.Status.CANCELLED and who == "requester" and item.status == ProRequest.Status.ACCEPTED and (
                item.starts_at - now < timedelta(hours=settings.PRO_CANCEL_HOURS)):
            continue
        shown.append((to, LABELS[to]))
    return shown


def move(user, item, to, note=""):
    with transaction.atomic():
        item = ProRequest.objects.select_for_update().select_related("profile__user", "requester").get(pk=item.pk)
        if to not in dict(actions(user, item)):
            raise ProError("ما تقدر تغيّر الطلب لهالحالة الحين.")
        now = timezone.now()
        item.status = to
        if to in (ProRequest.Status.ACCEPTED, ProRequest.Status.DECLINED):
            item.responded_at = now
            item.professional_note = note.strip()[:300]
        if to == ProRequest.Status.COMPLETED:
            item.completed_at = now
        if to == ProRequest.Status.CANCELLED:
            item.cancelled_by, item.cancel_reason = user, note.strip()[:300]
        item.save()
    _announce(user, item)
    return item


def _announce(user, item):
    url = item.get_absolute_url()
    pro, requester, service = item.profile.user, item.requester, item.get_service_type_display()
    S = ProRequest.Status
    if item.status == S.ACCEPTED:
        notify(requester, K, f"أبشر! {item.profile.display_name} وافق على طلبك 🤝", f"{service} يوم {_when(item.starts_at)}.", url,
               key=f"pro-request-{item.pk}-accepted", event="pro.request_accepted",
               details=_facts(item, ("للتواصل", item.profile.contact_info), ("رده", item.professional_note)))
    elif item.status == S.DECLINED:
        notify(requester, K, f"{item.profile.display_name} اعتذر هالمرة", f"{service} يوم {_when(item.starts_at)}. فيه غيره في طاقم المباريات بتقسيمة.",
               url, key=f"pro-request-{item.pk}-declined", event="pro.request_declined",
               details=[("رده", item.professional_note)])
    elif item.status == S.CANCELLED:
        other = requester if user.pk == pro.pk else pro
        notify(other, K, "الطلب انلغى", f"{service} يوم {_when(item.starts_at)}." + (f" السبب: {item.cancel_reason}" if item.cancel_reason else ""),
               url, key=f"pro-request-{item.pk}-cancelled", event="pro.request_cancelled")
    elif item.status == S.COMPLETED:
        notify(pro, K, "خلص العمل، يعطيك العافية 🙌", f"{service} مع {requester}.", url,
               key=f"pro-request-{item.pk}-completed-pro", event="pro.request_completed")
        notify(requester, K, f"كيف كان {item.profile.display_name}؟ ⭐", "قيّم شغله بدقيقة وساعد غيرك يختار.", url,
               key=f"pro-request-{item.pk}-completed-requester", event="pro.request_completed")


def contact_visible(user, item):
    """Contact details only after the professional accepts (and while the job is live or done)."""
    return item.status in (ProRequest.Status.ACCEPTED, ProRequest.Status.COMPLETED) and side(user, item) is not None


# ---------------------------------------------------------------- reviews

def add_review(user, item, rating_value, comment=""):
    if user.pk != item.requester_id:
        raise ProError("التقييم لمن طلب الخدمة بس.")
    if item.status != ProRequest.Status.COMPLETED:
        raise ProError("تقدر تقيّم بعد ما يكتمل العمل.")
    if user.pk == item.profile.user_id:
        raise ProError("ما تقدر تقيّم نفسك.")
    if not 1 <= int(rating_value) <= 5:
        raise ProError("التقييم من ١ إلى ٥.")
    try:
        with transaction.atomic():
            review = ProReview.objects.create(request=item, profile=item.profile, reviewer=user, rating=int(rating_value),
                                              comment=comment.strip()[:800])
    except IntegrityError as error:
        raise ProError("قيّمت هالعمل من قبل.") from error
    notify(item.profile.user, K, "جاك تقييم جديد، شف رأي العميل ⭐", f"{review.rating} من ٥ على {item.get_service_type_display()}.",
           item.profile.get_absolute_url(), key=f"pro-review-{review.pk}", event="pro.review_new")
    return review


def report_review(user, review, reason):
    if user.pk != review.profile.user_id:
        raise ProError("البلاغ لصاحب الملف بس.")
    if review.reported_at:
        raise ProError("بلّغت عن هالتقييم من قبل.")
    review.report_reason, review.reported_at = reason.strip()[:300], timezone.now()
    review.save(update_fields=["report_reason", "reported_at"])
    notify_many(routing.admins(), Notification.Kind.ADMIN, "بلاغ على تقييم طاقم", review.report_reason or "بدون سبب",
                f"/admin/professionals/proreview/{review.pk}/change/", key=f"pro-review-report-{review.pk}")


# ---------------------------------------------------------------- reminders

def send_reminders(now=None):
    """A day before each accepted job, remind both sides once."""
    now = now or timezone.now()
    due = ProRequest.objects.filter(status=ProRequest.Status.ACCEPTED, starts_at__gt=now, starts_at__lte=now + timedelta(hours=24)
                                    ).select_related("profile__user", "requester")
    sent = 0
    for item in due:
        text = f"{item.get_service_type_display()} يوم {_when(item.starts_at)}" + (f" في {item.venue}" if item.venue else "") + "."
        sent += bool(notify(item.profile.user, K, "عندك شغل قريب، استعد ⏰", text, item.get_absolute_url(),
                            key=f"pro-request-{item.pk}-remind-pro", event="pro.request_reminder"))
        sent += bool(notify(item.requester, K, f"{item.profile.display_name} معك بكرة ⏰", text, item.get_absolute_url(),
                            key=f"pro-request-{item.pk}-remind-requester", event="pro.request_reminder"))
    return sent
