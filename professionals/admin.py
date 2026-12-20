"""Admin: content (tests, timelines, question bank, law versions, badges), moderation and human review.

Sensitive configuration follows Django model permissions; every admin change and action is recorded in the admin
log (LogEntry) through log_change.
"""
from django.contrib import admin, messages
from django.utils import timezone
from django.utils.html import format_html

from accounts.adminkit import PrivateFilesAdmin

from . import badges, jobs, licensing, referee
from .models import (
    Album, Assessment, BadgeAward, BadgeDefinition, CommentaryEvent, CommentaryTest, LawVersion, PortfolioCategory,
    PortfolioItem, ProfessionalProfile, ProRequest, ProReview, Qualification, Recording, RefereeAnswer, RefereeAttempt,
    RefereeChoice, RefereeLicense, RefereeQuestion, RefereeTest, RefereeTopic, Specialty, WorkEntry,
)


def _log(modeladmin, request, obj, message):
    modeladmin.log_change(request, obj, message)


@admin.register(Specialty)
class SpecialtyAdmin(admin.ModelAdmin):
    list_display = ("name", "group", "order", "is_active")
    list_filter = ("group", "is_active")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(PortfolioCategory)
class PortfolioCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "order", "is_active")
    prepopulated_fields = {"slug": ("name",)}


class WorkInline(admin.TabularInline):
    model = WorkEntry
    extra = 0


@admin.register(ProfessionalProfile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("display_name", "kind", "user", "city", "is_published", "verification", "updated_at")
    list_filter = ("kind", "is_published", "verification", "city")
    search_fields = ("display_name", "user__username", "user__email")
    raw_id_fields = ("user",)
    inlines = [WorkInline]
    actions = ["verify", "unpublish"]

    @admin.action(description="وثّق الملف (خبرة متحقق منها)")
    def verify(self, request, queryset):
        for profile in queryset:
            profile.verification = ProfessionalProfile.Verification.VERIFIED
            profile.save(update_fields=["verification"])
            _log(self, request, profile, "وثّق الملف")

    @admin.action(description="أخفِ الملف عن الناس")
    def unpublish(self, request, queryset):
        for profile in queryset:
            profile.is_published = False
            profile.save(update_fields=["is_published"])
            _log(self, request, profile, "أخفى الملف")


@admin.register(Qualification)
class QualificationAdmin(PrivateFilesAdmin):
    list_display = ("title", "issuer", "profile", "status", "created_at")
    list_filter = ("status",)
    readonly_fields = ("reviewed_by", "reviewed_at")
    actions = ["approve", "reject"]

    def _decide(self, request, queryset, status):
        for item in queryset:
            item.status, item.reviewed_by, item.reviewed_at = status, request.user, timezone.now()
            item.save(update_fields=["status", "reviewed_by", "reviewed_at"])
            _log(self, request, item, f"المؤهل: {item.get_status_display()}")

    @admin.action(description="وثّق المؤهل بعد مراجعة المستند")
    def approve(self, request, queryset):
        self._decide(request, queryset, Qualification.Status.VERIFIED)

    @admin.action(description="ارفض المؤهل")
    def reject(self, request, queryset):
        self._decide(request, queryset, Qualification.Status.REJECTED)


@admin.register(Album)
class AlbumAdmin(admin.ModelAdmin):
    list_display = ("title", "profile", "is_public", "is_archived", "created_at")
    list_filter = ("is_public", "is_archived")
    raw_id_fields = ("profile", "match", "tournament", "cover")


@admin.register(PortfolioItem)
class PortfolioItemAdmin(PrivateFilesAdmin):
    list_display = ("__str__", "profile", "is_public", "is_hidden_by_staff", "is_archived", "created_at")
    list_filter = ("is_public", "is_hidden_by_staff", "is_archived")
    raw_id_fields = ("profile", "album", "match", "tournament")
    readonly_fields = ("files", "width", "height")
    exclude = ("original", "preview", "thumb")

    @admin.display(description="الملفات")
    def files(self, obj):
        # Private storage has no public URL; the photos open inside the platform after a permission check.
        return " · ".join(f.name for f in (obj.original, obj.preview, obj.thumb) if f) or "—"
    actions = ["hide", "unhide"]

    @admin.action(description="أخفِ الصورة (إشراف أو طلب إزالة)")
    def hide(self, request, queryset):
        for item in queryset:
            item.is_hidden_by_staff = True
            item.save(update_fields=["is_hidden_by_staff"])
            _log(self, request, item, "أخفى الصورة")

    @admin.action(description="أرجع الصورة")
    def unhide(self, request, queryset):
        for item in queryset:
            item.is_hidden_by_staff = False
            item.save(update_fields=["is_hidden_by_staff"])
            _log(self, request, item, "أرجع الصورة")


class EventInline(admin.TabularInline):
    model = CommentaryEvent
    extra = 1


@admin.register(CommentaryTest)
class CommentaryTestAdmin(PrivateFilesAdmin):
    list_display = ("title", "kind", "video_duration", "pass_score", "timeline_verified", "is_active")
    list_filter = ("kind", "is_active", "timeline_verified")
    readonly_fields = ("verified_by", "verified_at")
    inlines = [EventInline]
    actions = ["verify_timeline"]

    def save_formset(self, request, form, formset, change):
        super().save_formset(request, form, formset, change)
        test = form.instance
        if change and formset.has_changed() and test.timeline_verified:  # an edited timeline must be verified again
            test.timeline_verified, test.verified_by, test.verified_at = False, None, None
            test.save(update_fields=["timeline_verified", "verified_by", "verified_at"])
            messages.warning(request, "تعدّلت الأحداث، فرجع الخط الزمني غير متحقق منه. راجعه واعتمده من جديد.")

    @admin.action(description="اعتمد الخط الزمني بعد مطابقته مع الفيديو")
    def verify_timeline(self, request, queryset):
        for test in queryset:
            if not test.events.exists():
                messages.error(request, f"«{test}» ما فيه أحداث.")
                continue
            test.timeline_verified, test.verified_by, test.verified_at = True, request.user, timezone.now()
            test.save(update_fields=["timeline_verified", "verified_by", "verified_at"])
            _log(self, request, test, "اعتمد الخط الزمني")


@admin.register(Recording)
class RecordingAdmin(PrivateFilesAdmin):
    search_fields = ("title", "user__username")
    list_display = ("__str__", "user", "test", "duration", "is_published", "created_at")
    list_filter = ("is_published",)
    raw_id_fields = ("user",)
    readonly_fields = ("audio_file", "mime", "size", "duration", "video_offset", "consent_at")
    exclude = ("audio",)

    @admin.display(description="ملف الصوت")
    def audio_file(self, obj):
        return obj.audio.name or "—"  # private: played inside the platform after a permission check
    actions = ["unpublish"]

    @admin.action(description="أوقف نشر التسجيل (إشراف)")
    def unpublish(self, request, queryset):
        for item in queryset:
            item.is_published = False
            item.save(update_fields=["is_published"])
            _log(self, request, item, "أوقف نشر التسجيل")


@admin.register(Assessment)
class AssessmentAdmin(admin.ModelAdmin):
    search_fields = ("recording__user__username", "recording__title")
    list_display = ("recording", "test", "status", "overall", "review", "created_at")
    list_filter = ("status", "review", "test")
    readonly_fields = ("recording", "test", "stt_provider", "feedback_provider", "transcript", "words", "features", "events",
                       "scores", "weights", "overall", "passed", "tries", "started_at", "completed_at", "failure_reason")
    fields = ("recording", "test", "status", "overall", "passed", "scores", "events", "transcript", "explanation", "strengths",
              "improvements", "review", "review_reason", "review_note", "stt_provider", "feedback_provider", "features",
              "weights", "tries", "started_at", "completed_at", "failure_reason")
    actions = ["requeue", "mark_reviewed"]

    @admin.action(description="أعد التقييم (للفاشلة أو المعلّقة)")
    def requeue(self, request, queryset):
        done = sum(1 for item in queryset if jobs.retry(item))
        messages.info(request, f"رجع {done} للطابور.")

    @admin.action(description="خلصت المراجعة البشرية")
    def mark_reviewed(self, request, queryset):
        for item in queryset:
            item.review = "reviewed"
            item.save(update_fields=["review"])
            _log(self, request, item, "خلص المراجعة البشرية")


@admin.action(description="اعتبره الإصدار الحالي")
def make_current(modeladmin, request, queryset):
    if queryset.count() != 1:
        messages.error(request, "اختر إصدار واحد.")
        return
    version = queryset.first()
    LawVersion.objects.filter(is_current=True).update(is_current=False)
    version.is_current, version.is_outdated = True, False
    version.save(update_fields=["is_current", "is_outdated"])
    _log(modeladmin, request, version, "صار الإصدار الحالي")


@admin.action(description="علّمه قديم: الشارات تصير قديمة والأسئلة تحتاج مراجعة")
def mark_outdated(modeladmin, request, queryset):
    for version in queryset:
        version.is_outdated, version.is_current = True, False
        version.save(update_fields=["is_outdated", "is_current"])
        version.questions.filter(status=RefereeQuestion.Status.REVIEWED).update(status=RefereeQuestion.Status.NEEDS_REVIEW)
        for award in BadgeAward.objects.filter(law_version=version, status=BadgeAward.Status.ACTIVE):
            badges.change_status(award, BadgeAward.Status.OUTDATED, f"تغيّرت قوانين اللعبة بعد إصدار {version}.")
        _log(modeladmin, request, version, "علّمه قديم")


def _external(url, label="افتح المرجع"):
    return format_html('<a href="{}" target="_blank" rel="noopener">{} ↗</a>', url, label) if url else "—"


@admin.register(LawVersion)
class LawVersionAdmin(admin.ModelAdmin):
    list_display = ("name", "effective_from", "is_current", "is_outdated", "source")
    actions = [make_current, mark_outdated]

    @admin.display(description="المصدر الرسمي")
    def source(self, obj):
        return _external(obj.source_url, "IFAB")


@admin.register(RefereeTopic)
class RefereeTopicAdmin(admin.ModelAdmin):
    list_display = ("name", "order", "questions_count", "reference")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}

    @admin.display(description="الأسئلة")
    def questions_count(self, obj):
        return obj.questions.count()

    @admin.display(description="نص القانون")
    def reference(self, obj):
        return _external(obj.reference_url)


class ChoiceInline(admin.TabularInline):
    model = RefereeChoice
    extra = 3


@admin.register(RefereeQuestion)
class RefereeQuestionAdmin(PrivateFilesAdmin):
    list_display = ("__str__", "topic", "kind", "difficulty", "law_version", "status", "is_ambiguous")
    list_filter = ("status", "kind", "topic", "law_version", "difficulty", "is_ambiguous")
    search_fields = ("prompt", "law_reference")
    readonly_fields = ("reviewed_by", "reviewed_at")
    inlines = [ChoiceInline]
    actions = ["mark_reviewed", "retire"]

    @admin.action(description="اعتمدها كمراجعة من خبير")
    def mark_reviewed(self, request, queryset):
        for question in queryset:
            if question.choices.filter(is_correct=True).count() != 1:
                messages.error(request, f"«{question}» لازم يكون فيه خيار صحيح واحد بالضبط.")
                continue
            question.status, question.reviewed_by, question.reviewed_at = RefereeQuestion.Status.REVIEWED, request.user, timezone.now()
            question.save(update_fields=["status", "reviewed_by", "reviewed_at"])
            _log(self, request, question, "اعتمد السؤال")

    @admin.action(description="أوقف السؤال")
    def retire(self, request, queryset):
        for question in queryset:
            question.status = RefereeQuestion.Status.RETIRED
            question.save(update_fields=["status"])
            _log(self, request, question, "أوقف السؤال")


@admin.register(RefereeTest)
class RefereeTestAdmin(admin.ModelAdmin):
    list_display = ("title", "role", "level", "law_version", "question_count", "pass_score", "pool_size", "is_active")
    list_filter = ("level", "is_active", "law_version", "role")
    filter_horizontal = ("topics",)

    @admin.display(description="أسئلة معتمدة في البنك")
    def pool_size(self, obj):
        return obj.pool().count()


@admin.register(RefereeLicense)
class RefereeLicenseAdmin(admin.ModelAdmin):
    list_display = ("profile", "user", "test", "status", "score", "passed_badge", "number", "changed")
    list_filter = ("status", "test")
    search_fields = ("profile__display_name", "profile__user__username", "number")
    list_select_related = ("profile__user", "test", "attempt")
    readonly_fields = ("profile", "test", "attempt_link", "score", "passed_badge", "status", "decided_by", "decided_at", "number",
                       "issued_at", "certificate", "created_at")
    fields = ("profile", "test", "attempt_link", "score", "passed_badge", "status", "note", "decided_by", "decided_at", "number",
              "issued_at", "certificate")
    actions = ["approve", "reject"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="آخر تحديث", ordering="updated_at")
    def changed(self, obj):
        return obj.updated_at

    @admin.display(description="الحساب")
    def user(self, obj):
        return obj.profile.user

    @admin.display(description="النتيجة")
    def score(self, obj):
        return f"{obj.attempt.score:g}٪" if obj.attempt and obj.attempt.score is not None else "—"

    @admin.display(description="اجتاز الاختبار؟")
    def passed_badge(self, obj):
        if not obj.attempt or obj.attempt.passed is None:
            return "ينتظر التصحيح" if obj.attempt else "—"
        return format_html('<b style="color:{}">{}</b>', "#0fb98a" if obj.attempt.passed else "#e5484d",
                           "اجتاز ✓" if obj.attempt.passed else "ما اجتاز ✗")

    @admin.display(description="المحاولة")
    def attempt_link(self, obj):
        if not obj.attempt_id:
            return "—"
        return format_html('<a href="/admin/professionals/refereeattempt/{}/change/">الإجابات والتصحيح</a>', obj.attempt_id)

    @admin.display(description="الشهادة")
    def certificate(self, obj):
        return _external(obj.get_certificate_url(), "افتح الشهادة") if obj.number else "تصدر لحالها أول ما يجتاز"

    @admin.action(description="أصدر الشهادة أو رجّعها (للي اجتاز بس)")
    def approve(self, request, queryset):
        done = 0
        for license in queryset.select_related("attempt", "profile__user", "test__role"):
            try:
                licensing.issue(license, by=request.user)
                _log(self, request, license, f"أصدر الشهادة {license.number}")
                done += 1
            except licensing.LicenseError as error:
                messages.error(request, f"{license}: {error}")
        if done:
            messages.success(request, f"صدرت {done} شهادة.")

    @admin.action(description="اسحب الشهادة")
    def reject(self, request, queryset):
        for license in queryset.select_related("attempt", "profile__user"):
            try:
                licensing.revoke(license, request.user, license.note)
                _log(self, request, license, "سحب الشهادة")
            except licensing.LicenseError as error:
                messages.error(request, f"{license}: {error}")


class AnswerInline(admin.TabularInline):
    model = RefereeAnswer
    extra = 0
    can_delete = False
    fields = ("question", "choice", "explanation", "decision_correct", "explanation_score", "score", "verdict", "needs_review", "graded_by")
    readonly_fields = ("question", "choice", "explanation", "decision_correct", "score", "graded_by")


@admin.register(RefereeAttempt)
class RefereeAttemptAdmin(admin.ModelAdmin):
    search_fields = ("user__username",)
    list_display = ("user", "test", "status", "score", "passed", "review", "started_at")
    list_filter = ("status", "review", "test")
    readonly_fields = ("user", "test", "law_version", "started_at", "deadline", "submitted_at", "completed_at", "score", "passed")
    inlines = [AnswerInline]
    actions = ["finish_review"]

    @admin.action(description="خلصت مراجعة الإجابات: احسب النتيجة")
    def finish_review(self, request, queryset):
        for attempt in queryset:
            try:
                referee.finish_review(attempt)
                _log(self, request, attempt, "خلص المراجعة البشرية")
            except referee.RefereeError as error:
                messages.error(request, f"{attempt}: {error}")


@admin.register(BadgeDefinition)
class BadgeDefinitionAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "category", "pass_score", "validity_days", "is_active")
    list_filter = ("kind", "is_active")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(BadgeAward)
class BadgeAwardAdmin(admin.ModelAdmin):
    search_fields = ("user__username",)
    list_display = ("badge", "user", "score", "status", "law_version", "awarded_at", "expires_at")
    list_filter = ("status", "badge")
    readonly_fields = ("user", "badge", "score", "law_version", "assessment", "attempt", "awarded_at", "status")
    actions = ["revoke", "outdate"]

    def has_add_permission(self, request):  # badges come only from assessments
        return False

    @admin.action(description="اسحب الشارة")
    def revoke(self, request, queryset):
        for award in queryset:
            badges.change_status(award, BadgeAward.Status.REVOKED, "سحبتها إدارة تقسيمة بعد المراجعة.")
            _log(self, request, award, "سحب الشارة")

    @admin.action(description="علّمها قديمة")
    def outdate(self, request, queryset):
        for award in queryset:
            badges.change_status(award, BadgeAward.Status.OUTDATED, "تحتاج تجديد على القوانين الحالية.")
            _log(self, request, award, "علّم الشارة قديمة")


@admin.register(ProRequest)
class ProRequestAdmin(admin.ModelAdmin):
    search_fields = ("profile__display_name", "requester__username", "venue")
    list_display = ("__str__", "requester", "status", "starts_at", "created_at")
    list_filter = ("status", "service_type")
    raw_id_fields = ("profile", "requester", "match", "tournament", "cancelled_by")


@admin.register(ProReview)
class ProReviewAdmin(admin.ModelAdmin):
    search_fields = ("profile__display_name", "reviewer__username", "comment")
    list_display = ("profile", "reviewer", "rating", "is_hidden", "reported_at", "created_at")
    list_filter = ("is_hidden", "rating")
    readonly_fields = ("request", "profile", "reviewer", "rating", "comment", "report_reason", "reported_at")
    actions = ["hide", "unhide"]

    @admin.action(description="أخفِ التقييم")
    def hide(self, request, queryset):
        for review in queryset:
            review.is_hidden = True
            review.save(update_fields=["is_hidden"])
            _log(self, request, review, "أخفى التقييم")

    @admin.action(description="أرجع التقييم")
    def unhide(self, request, queryset):
        for review in queryset:
            review.is_hidden = False
            review.save(update_fields=["is_hidden"])
            _log(self, request, review, "أرجع التقييم")
