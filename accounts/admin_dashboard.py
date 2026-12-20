"""The admin home page: the numbers staff look at first, and everything waiting for a staff decision.

Each item links to the admin list already filtered to what needs doing. Counts only; no personal data.
"""
from django.db.models import Count
from django.urls import reverse
from django.utils import timezone


def _link(name, query=""):
    return reverse(f"admin:{name}_changelist") + (f"?{query}" if query else "")


def _todo(user):
    from market.models import ServiceReview
    from professionals.models import ProReview, Qualification, RefereeAttempt, RefereeQuestion
    from scouting.models import ScoutProfile, ScoutRequest
    from stadiums.models import Stadium

    items = [
        ("stadiums.change_stadium", "ملاعب بانتظار المراجعة", "اعتمدها أو ارفضها من قائمة الإجراءات",
         Stadium.objects.filter(status=Stadium.Status.PENDING), "stadiums_stadium", "status__exact=pending", "▣"),
        ("scouting.change_scoutprofile", "كشافين ينتظرون التوثيق", "تحقق من الجهة قبل التوثيق",
         ScoutProfile.objects.filter(verification="pending"), "scouting_scoutprofile", "verification__exact=pending", "◎"),
        ("professionals.change_refereeattempt", "اختبارات تحكيم تنتظر تصحيحك", "فيها إجابات مفتوحة. لو اجتاز بعد التصحيح تصدر شهادته لحالها",
         RefereeAttempt.objects.filter(status="needs_review"), "professionals_refereeattempt", "status__exact=needs_review", "🏅"),
        ("professionals.change_qualification", "شهادات مهنية للمراجعة", "شهادات الحكام والمعلقين والمصورين",
         Qualification.objects.filter(status="pending"), "professionals_qualification", "status__exact=pending", "✦"),
        ("professionals.change_refereequestion", "أسئلة تحكيم تحتاج مراجعة", "قبل ما تدخل اختبارات الأكاديمية",
         RefereeQuestion.objects.filter(status="needs_review"), "professionals_refereequestion", "status__exact=needs_review", "?"),
        ("scouting.change_scoutrequest", "طلبات كشافين عليها بلاغ", "بلّغ عنها لاعبين",
         ScoutRequest.objects.filter(reported=True), "scouting_scoutrequest", "reported__exact=1", "⚑"),
        ("market.change_servicereview", "تقييمات خدمات عليها بلاغ", "قرر تخفيها أو تبقيها",
         ServiceReview.objects.filter(reported_at__isnull=False, is_hidden=False), "market_servicereview", "is_hidden__exact=0", "★"),
        ("professionals.change_proreview", "تقييمات محترفين عليها بلاغ", "قرر تخفيها أو تبقيها",
         ProReview.objects.filter(reported_at__isnull=False, is_hidden=False), "professionals_proreview", "is_hidden__exact=0", "★"),
    ]
    todo = []
    for perm, title, hint, qs, admin_name, query, icon in items:
        if user.has_perm(perm):
            todo.append({"title": title, "hint": hint, "count": qs.count(), "url": _link(admin_name, query), "icon": icon})
    todo.sort(key=lambda item: -item["count"])
    return todo


def _kpis(user):
    from accounts.models import User
    from bookings.models import Booking
    from market.models import Service
    from stadiums.models import Stadium
    from tournaments.models import Tournament

    today = timezone.localdate()
    counts = dict(User.objects.filter(is_active=True).values_list("role").annotate(n=Count("id")))
    kpis = [
        {"label": "الحسابات", "value": User.objects.filter(is_active=True).count(), "sub": f"{counts.get('player', 0)} لاعب",
         "url": _link("accounts_user") if user.has_perm("accounts.view_user") else ""},
        {"label": "ملاعب معتمدة", "value": Stadium.objects.filter(status=Stadium.Status.APPROVED, is_active=True).count(),
         "sub": f"{counts.get('stadium_owner', 0)} مالك", "url": _link("stadiums_stadium", "status__exact=approved") if user.has_perm("stadiums.view_stadium") else ""},
        {"label": "حجوزات اليوم", "value": Booking.objects.filter(start__date=today).exclude(status__in=["cancelled", "rejected"]).count(),
         "sub": f"{Booking.objects.filter(status='pending').count()} تنتظر المالك", "url": _link("bookings_booking", "status__exact=pending") if user.has_perm("bookings.view_booking") else ""},
        {"label": "بطولات شغالة", "value": Tournament.objects.filter(status__in=["open", "upcoming", "ongoing"]).count(),
         "sub": f"{counts.get('organizer', 0)} منظم", "url": _link("tournaments_tournament") if user.has_perm("tournaments.view_tournament") else ""},
        {"label": "خدمات منشورة", "value": Service.objects.filter(status="published").count(),
         "sub": f"{counts.get('provider', 0)} مقدم خدمة", "url": _link("market_service", "status__exact=published") if user.has_perm("market.view_service") else ""},
    ]
    return kpis


def _referee_desk(user):
    """The referee academy at a glance, with the official sources the questions are written from."""
    if not user.has_perm("professionals.view_refereequestion"):
        return None
    from professionals.models import LawVersion, RefereeLicense, RefereeQuestion, RefereeTest, RefereeTopic

    version = LawVersion.objects.filter(is_current=True).first()
    return {
        "version": version,
        "questions": RefereeQuestion.objects.filter(status="reviewed").count(),
        "tests": RefereeTest.objects.filter(is_active=True).count(),
        "approved": RefereeLicense.objects.filter(status="approved").count(),
        "topics": list(RefereeTopic.objects.exclude(reference_url="").order_by("order")),
        "links": {"questions": _link("professionals_refereequestion"), "tests": _link("professionals_refereetest"),
                  "licenses": _link("professionals_refereelicense"), "topics": _link("professionals_refereetopic")},
        "sources": [
            ("قوانين اللعبة (IFAB)", "https://www.theifab.com/laws/latest/about-the-laws/"),
            ("تعديلات القوانين 2026/27", "https://www.theifab.com/law-changes/latest/"),
            ("بروتوكول حكم الفيديو (VAR)", "https://www.theifab.com/laws/latest/video-assistant-referee-var-protocol/"),
            ("التحكيم في فيفا", "https://inside.fifa.com/refereeing"),
            ("نسخة PDF من القوانين 2026/27", "https://downloads.theifab.com/downloads/laws-of-the-game-202627-double-pages?l=en"),
        ],
    }


def context(request):
    todo = _todo(request.user)
    return {"km_kpis": _kpis(request.user), "km_todo": todo, "km_todo_total": sum(item["count"] for item in todo),
            "km_ref": _referee_desk(request.user)}
