from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import commentary, jobs, policy, referee, services
from .models import (
    Assessment, BadgeAward, BadgeDefinition, CommentaryTest, Kind, ProfessionalProfile, Recording, RefereeAnswer, RefereeAttempt,
    RefereeLicense,
    RefereeQuestion,
)


def _trainee(request):
    if not policy.can_train(request.user):
        messages.info(request, "الأكاديمية للاعبين والمنظمين ومقدمي الخدمات.")
        return False
    return True


# ---------------------------------------------------------------- commentary

@login_required
def commentary_home(request):
    if not _trainee(request):
        return redirect(request.user.home_url)
    tests = [t for t in CommentaryTest.objects.filter(is_active=True, timeline_verified=True).prefetch_related("events") if t.events.all()]
    mine = Recording.objects.filter(user=request.user).select_related("test", "assessment")[:8]
    return render(request, "professionals/commentary_home.html", {
        "section": "academy", "tests": tests, "recordings": mine,
        "badges": BadgeDefinition.objects.filter(is_active=True, kind=Kind.COMMENTATOR).select_related("commentary_test"),
    })


@login_required
def commentary_test(request, pk):
    if not _trainee(request):
        return redirect(request.user.home_url)
    test = get_object_or_404(CommentaryTest, pk=pk)
    if not test.is_ready:
        raise Http404
    return render(request, "professionals/commentary_test.html", {
        "section": "academy", "test": test, "criteria": commentary.CRITERIA, "weights": commentary.weights_for(test),
        "events_count": test.events.count(),
    })


@login_required
@require_POST
def upload_recording(request):
    if not policy.can_train(request.user):
        return JsonResponse({"error": "هالحساب ما يقدر يسجل."}, status=403)
    upload = request.FILES.get("audio")
    if not upload:
        return JsonResponse({"error": "ما وصل التسجيل."}, status=400)
    test = None
    if request.POST.get("test"):
        test = CommentaryTest.objects.filter(pk=request.POST["test"]).first()
        if test is None:
            return JsonResponse({"error": "الاختبار مو موجود."}, status=404)
    try:
        offset = float(request.POST.get("offset") or 0)
        duration = float(request.POST.get("duration") or 0) or None
    except ValueError:
        offset, duration = 0.0, None
    try:
        recording = services.save_recording(request.user, upload, test=test, offset=offset, client_duration=duration,
                                            title=request.POST.get("title", ""), consent=request.POST.get("consent") == "1")
    except services.ProError as error:
        if request.headers.get("x-requested-with") == "fetch":
            return JsonResponse({"error": str(error)}, status=400)
        messages.error(request, str(error))
        return redirect("professionals:recordings")
    url = f"/pro/recordings/{recording.pk}/"
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"url": url})
    messages.success(request, "انحفظ التسجيل ✅")
    return redirect(url)


@login_required
def recordings(request):
    if not _trainee(request):
        return redirect(request.user.home_url)
    items = Recording.objects.filter(user=request.user).select_related("test", "assessment")
    pro = request.user.pro_profiles.filter(kind=Kind.COMMENTATOR).first()
    return render(request, "professionals/recordings.html", {"section": "academy", "recordings": items, "pro": pro})


def recording_detail(request, pk):
    recording = get_object_or_404(Recording.objects.select_related("test", "user"), pk=pk)
    owner = request.user.is_authenticated and request.user.pk == recording.user_id
    if not (owner or (request.user.is_authenticated and request.user.is_staff) or policy.recording_visible(recording)):
        raise Http404
    assessment = Assessment.objects.filter(recording=recording).first()
    pro = recording.user.pro_profiles.filter(kind=Kind.COMMENTATOR).first()
    show_result = assessment and (owner or (pro and pro.show_assessments))
    return render(request, "professionals/recording.html", {
        "section": "academy" if owner else "pros", "recording": recording, "assessment": assessment, "owner": owner,
        "pro": pro, "show_result": show_result, "criteria": commentary.CRITERIA,
        "badges": BadgeAward.objects.filter(assessment=assessment) if assessment else [],
        "rows": [(key, label, (assessment.scores or {}).get(key), (assessment.weights or {}).get(key))
                 for key, label in commentary.CRITERIA.items()] if assessment else [],
    })


@login_required
def recording_status(request, pk):
    recording = get_object_or_404(Recording, pk=pk, user=request.user)
    assessment = Assessment.objects.filter(recording=recording).first()
    return JsonResponse({"status": assessment.status if assessment else "none",
                         "label": assessment.get_status_display() if assessment else ""})


@login_required
@require_POST
def recording_action(request, pk, action):
    recording = get_object_or_404(Recording, pk=pk, user=request.user)
    if action == "publish":
        if not policy.can_publish(request.user):
            messages.error(request, "النشر لمن عمره ١٨ وأكثر حسب تاريخ ميلادك.")
        else:
            recording.is_published = True
            recording.save(update_fields=["is_published"])
            messages.success(request, "صار التسجيل يطلع في ملفك لو ملفك منشور.")
    elif action == "unpublish":
        recording.is_published = False
        recording.save(update_fields=["is_published"])
    elif action == "delete":
        services.delete_recording(recording)
        messages.info(request, "انحذف التسجيل وملفه نهائيًا.")
        return redirect("professionals:recordings")
    elif action == "retry":
        assessment = Assessment.objects.filter(recording=recording).first()
        if assessment and jobs.retry(assessment):
            messages.info(request, "رجع التسجيل لطابور التقييم.")
        else:
            messages.error(request, "ما يحتاج إعادة.")
    elif action == "report":
        assessment = get_object_or_404(Assessment, recording=recording)
        try:
            services.request_review(request.user, assessment, request.POST.get("reason", ""))
            messages.info(request, "وصل طلبك للإدارة وبتراجع التقييم.")
        except services.ProError as error:
            messages.error(request, str(error))
    else:
        raise Http404
    return redirect("professionals:recording", recording.pk)


# ---------------------------------------------------------------- referee

@login_required
def referee_home(request):
    if not _trainee(request):
        return redirect(request.user.home_url)
    tests = [(t, t.pool().count()) for t in referee.tests_for(request.user)]
    return render(request, "professionals/referee_home.html", {
        "section": "academy", "tests": tests,
        "attempts": RefereeAttempt.objects.filter(user=request.user).select_related("test", "law_version")[:12],
        "badges": BadgeDefinition.objects.filter(is_active=True, kind=Kind.REFEREE).select_related("referee_test", "topic"),
        "earned": set(BadgeAward.objects.filter(user=request.user, status=BadgeAward.Status.ACTIVE).values_list("badge_id", flat=True)),
    })


@login_required
@require_POST
def referee_start(request, pk):
    if not policy.can_train(request.user):
        raise Http404
    from .models import RefereeTest

    test = get_object_or_404(RefereeTest, pk=pk, is_active=True)
    try:
        attempt = referee.start(request.user, test)
    except referee.RefereeError as error:
        messages.error(request, str(error))
        return redirect("professionals:referee")
    return redirect("professionals:attempt", attempt.pk)


@login_required
def attempt(request, pk):
    item = get_object_or_404(RefereeAttempt.objects.select_related("test", "law_version"), pk=pk)
    if item.user_id != request.user.pk and not request.user.is_staff:
        raise Http404
    answers = item.answers.select_related("question__topic", "choice").prefetch_related("question__choices")
    if item.status == RefereeAttempt.Status.IN_PROGRESS and item.user_id == request.user.pk:
        if request.method == "POST":
            submitted = {}
            for answer in answers:
                choice = request.POST.get(f"choice-{answer.pk}") or None
                submitted[answer.pk] = (int(choice) if choice and choice.isdigit() else None, request.POST.get(f"why-{answer.pk}", ""))
            try:
                referee.submit(item, submitted)
            except referee.RefereeError as error:
                messages.error(request, str(error))
            return redirect("professionals:attempt", item.pk)
        return render(request, "professionals/attempt_take.html", {"section": "academy", "attempt": item, "answers": answers,
                                                                   "video_kind": RefereeQuestion.QuestionKind.VIDEO})
    return render(request, "professionals/attempt_result.html", {
        "section": "academy", "attempt": item, "answers": answers, "owner": item.user_id == request.user.pk,
        "badges": BadgeAward.objects.filter(attempt=item).select_related("badge"),
        "ambiguous": RefereeAnswer.Verdict.AMBIGUOUS,
        "license": RefereeLicense.objects.filter(attempt=item, profile__user=request.user).first() if item.user_id == request.user.pk else None,
    })


@login_required
@require_POST
def attempt_action(request, pk, action):
    item = get_object_or_404(RefereeAttempt, pk=pk, user=request.user)
    if action in ("publish", "unpublish"):
        if item.status != RefereeAttempt.Status.COMPLETED:
            messages.error(request, "تقدر تنشر النتيجة بعد ما تكتمل.")
        else:
            item.is_public = action == "publish"
            item.save(update_fields=["is_public"])
    elif action == "report":
        try:
            services.request_review(request.user, item, request.POST.get("reason", ""))
            messages.info(request, "وصل طلب المراجعة للإدارة.")
        except services.ProError as error:
            messages.error(request, str(error))
    else:
        raise Http404
    return redirect("professionals:attempt", item.pk)


# ---------------------------------------------------------------- referee accreditation and certificate

@login_required
def license_status(request):
    from . import licensing

    profile = ProfessionalProfile.objects.filter(user=request.user, kind=Kind.REFEREE).first()
    if profile is None:
        messages.info(request, "سجّل بيانات الحكم واختر مجالك، وبعدها يطلع لك اختبار الشهادة.")
        return redirect("professionals:edit", "referee")
    licensing.sync(profile)
    mine = {row.test_id: row for row in licensing.for_user(request.user)}
    open_attempts = {a.test_id: a for a in RefereeAttempt.objects.filter(user=request.user, status=RefereeAttempt.Status.IN_PROGRESS)}
    rows = []
    for test in licensing.fields().prefetch_related("topics"):
        row = mine.get(test.pk)
        rows.append({"test": test, "license": row, "open": open_attempts.get(test.pk), "pool": test.pool().count(),
                     "state": row.status if row else "new"})
    rows.sort(key=lambda r: ({"approved": 0, "review": 1, "test": 2, "new": 3, "rejected": 4}[r["state"]], r["test"].order))
    issued = sum(1 for r in rows if r["state"] == "approved")
    return render(request, "professionals/license.html", {
        "section": "academy", "rows": rows, "issued": issued, "profile": profile,
        "current": 3 if issued else (2 if any(r["license"] and r["license"].attempt_id for r in rows) else 1),
    })


def certificate(request, number):
    from django.conf import settings

    import segno

    from . import licensing
    from .models import RefereeLicense

    license = get_object_or_404(RefereeLicense.objects.select_related("profile__user", "test__law_version", "test__role", "attempt"),
                                number=number)
    if not licensing.certificate_visible(request.user, license):
        raise Http404
    link = request.build_absolute_uri(license.get_certificate_url())
    return render(request, "professionals/certificate.html", {
        "license": license, "name": license.profile.user.get_full_name() or license.profile.display_name,
        "signer": settings.CERTIFICATE_SIGNER_NAME, "signer_title": settings.CERTIFICATE_SIGNER_TITLE,
        "qr": segno.make(link, error="m").svg_inline(dark="#1b1430", light=None, border=0, scale=3, omitsize=True), "link": link,
        "owner": request.user.is_authenticated and request.user.pk == license.profile.user_id,
    })
