"""Sports professionals: photographers, commentators and referees.

A professional profile is an add-on to an existing KAMMELNA account (one per kind), never a separate account.
Assessments, badges and hiring requests all hang off the same account.
"""
import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse

from accounts.models import SAUDI_CITIES

from .storage import private_storage

CITY_CHOICES = [(c, c) for c in SAUDI_CITIES]


def _private_path(folder):
    def upload_to(instance, filename):
        ext = (filename.rsplit(".", 1)[-1] if "." in filename else "bin").lower()[:5]
        return f"{folder}/{uuid.uuid4().hex}.{ext}"
    upload_to.__name__ = f"upload_{folder.replace('/', '_')}"
    return upload_to


def photo_original_path(instance, filename):
    return _private_path("portfolio/original")(instance, filename)


def photo_preview_path(instance, filename):
    return _private_path("portfolio/preview")(instance, filename)


def photo_thumb_path(instance, filename):
    return _private_path("portfolio/thumb")(instance, filename)


def recording_path(instance, filename):
    return _private_path("recordings")(instance, filename)


def test_video_path(instance, filename):
    return _private_path("test-videos")(instance, filename)


def document_path(instance, filename):
    return _private_path("qualifications")(instance, filename)


class Kind(models.TextChoices):
    PHOTOGRAPHER = "photographer", "مصوّر رياضي"
    COMMENTATOR = "commentator", "معلّق"
    REFEREE = "referee", "حكم"


KIND_ICONS = {"photographer": "◎", "commentator": "🎙", "referee": "⚑"}


# ---------------------------------------------------------------- shared profile

class Specialty(models.Model):
    """Configurable lists: photography specialties, commentary styles, referee roles and referee specialties."""

    class Group(models.TextChoices):
        PHOTO = "photo", "تخصص تصوير"
        STYLE = "style", "أسلوب تعليق"
        ROLE = "role", "دور تحكيمي"
        REFEREE = "referee", "تخصص تحكيمي"

    KIND_OF_GROUP = {"photo": Kind.PHOTOGRAPHER, "style": Kind.COMMENTATOR, "role": Kind.REFEREE, "referee": Kind.REFEREE}

    group = models.CharField("المجموعة", max_length=10, choices=Group.choices)
    name = models.CharField("الاسم", max_length=60)
    slug = models.SlugField("المعرّف", max_length=40, unique=True, allow_unicode=True)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)
    is_active = models.BooleanField("مفعّل", default=True)

    class Meta:
        verbose_name = "تخصص"
        verbose_name_plural = "التخصصات"
        ordering = ["group", "order", "name"]

    def __str__(self):
        return self.name

    @property
    def kind(self):
        return self.KIND_OF_GROUP[self.group]


class ProfessionalQuerySet(models.QuerySet):
    def published(self):
        """Profiles anyone may see: published, owner active. Adults only (see policy.is_public)."""
        from scouting.policy import adult_cutoff

        return self.filter(is_published=True, user__is_active=True,
                           user__profile__date_of_birth__isnull=False,
                           user__profile__date_of_birth__lte=adult_cutoff())


class ProfessionalProfile(models.Model):
    class Availability(models.TextChoices):
        AVAILABLE = "available", "متاح"
        LIMITED = "limited", "متاح بمواعيد محدودة"
        UNAVAILABLE = "unavailable", "مو متاح حاليًا"

    class Verification(models.TextChoices):
        SELF = "self", "خبرة يذكرها بنفسه"
        VERIFIED = "verified", "موثّق من تقسيمة"

    LANGUAGES = ["العربية", "الإنجليزية", "الفرنسية", "الأوردو", "الإسبانية"]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pro_profiles")
    kind = models.CharField("النوع", max_length=14, choices=Kind.choices)
    display_name = models.CharField("الاسم المهني", max_length=80)
    avatar = models.ImageField("الصورة", upload_to="pro/avatars/", blank=True)
    bio = models.TextField("نبذة", max_length=1200, blank=True)
    city = models.CharField("المدينة", max_length=60, choices=CITY_CHOICES)
    service_cities = models.CharField("مدن ثانية تخدمها", max_length=300, blank=True, help_text="افصل بينها بفاصلة.")
    years_experience = models.PositiveSmallIntegerField("سنوات الخبرة", default=0, validators=[MaxValueValidator(60)])
    specialties = models.ManyToManyField(Specialty, blank=True, verbose_name="التخصصات")
    languages = models.CharField("اللغات", max_length=120, blank=True, help_text="للمعلّقين. افصل بينها بفاصلة.")
    sports = models.CharField("الرياضات", max_length=120, default="كرة القدم")
    competitions = models.CharField("بطولات ومسابقات اشتغلت فيها", max_length=300, blank=True)
    availability = models.CharField("التوفر", max_length=12, choices=Availability.choices, default=Availability.AVAILABLE)
    availability_note = models.CharField("ملاحظة عن التوفر", max_length=160, blank=True)
    price_from = models.DecimalField("يبدأ السعر من (ر.س)", max_digits=8, decimal_places=2, null=True, blank=True,
                                     validators=[MinValueValidator(0)])
    price_note = models.CharField("تفاصيل الباقات والأسعار", max_length=300, blank=True)
    contact_info = models.CharField("طريقة التواصل معك", max_length=160, blank=True,
                                    help_text="ما تطلع لأحد إلا بعد ما تقبل طلبه.")
    is_published = models.BooleanField("الملف ظاهر للناس", default=False)
    show_assessments = models.BooleanField("أظهر نتائج الأكاديمية اللي أختارها في ملفي", default=False)
    verification = models.CharField("التوثيق", max_length=10, choices=Verification.choices, default=Verification.SELF)
    verification_note = models.CharField("ملاحظة التوثيق", max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ProfessionalQuerySet.as_manager()

    class Meta:
        verbose_name = "ملف في الطاقم"
        verbose_name_plural = "ملفات طاقم المباريات"
        ordering = ["-updated_at"]
        constraints = [models.UniqueConstraint(fields=["user", "kind"], name="one_profile_per_kind")]
        indexes = [models.Index(fields=["kind", "is_published", "city"])]

    def __str__(self):
        return f"{self.display_name} ({self.get_kind_display()})"

    def get_absolute_url(self):
        return reverse("professionals:profile", args=[self.kind, self.user.username])

    @property
    def icon(self):
        return KIND_ICONS[self.kind]

    @property
    def city_list(self):
        return [self.city, *[c.strip() for c in self.service_cities.split(",") if c.strip() and c.strip() != self.city]]

    @property
    def language_list(self):
        return [x.strip() for x in self.languages.split(",") if x.strip()]


class WorkEntry(models.Model):
    """Work history the professional declares. Shown as self-declared unless staff verify it."""

    profile = models.ForeignKey(ProfessionalProfile, on_delete=models.CASCADE, related_name="work")
    title = models.CharField("العمل", max_length=120)
    year = models.PositiveSmallIntegerField("السنة", null=True, blank=True, validators=[MinValueValidator(1950), MaxValueValidator(2100)])
    description = models.CharField("التفاصيل", max_length=300, blank=True)
    is_verified = models.BooleanField("وثّقته الإدارة", default=False)

    class Meta:
        verbose_name = "خبرة"
        verbose_name_plural = "الخبرات"
        ordering = ["-year", "-pk"]

    def __str__(self):
        return self.title


class Qualification(models.Model):
    """An official qualification (e.g. a federation referee grade). Public only after staff review the document."""

    class Status(models.TextChoices):
        PENDING = "pending", "بانتظار المراجعة"
        VERIFIED = "verified", "موثّق"
        REJECTED = "rejected", "مرفوض"

    profile = models.ForeignKey(ProfessionalProfile, on_delete=models.CASCADE, related_name="qualifications")
    title = models.CharField("المؤهل", max_length=120)
    issuer = models.CharField("الجهة المانحة", max_length=120)
    year = models.PositiveSmallIntegerField("السنة", null=True, blank=True, validators=[MinValueValidator(1950), MaxValueValidator(2100)])
    document = models.FileField("المستند", upload_to=document_path, storage=private_storage)
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField("ملاحظة المراجعة", max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "مؤهل رسمي"
        verbose_name_plural = "المؤهلات الرسمية"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} — {self.issuer}"


# ---------------------------------------------------------------- photographers

class PortfolioCategory(models.Model):
    name = models.CharField("الاسم", max_length=60)
    slug = models.SlugField("المعرّف", max_length=40, unique=True, allow_unicode=True)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)
    is_active = models.BooleanField("مفعّل", default=True)

    class Meta:
        verbose_name = "تصنيف أعمال"
        verbose_name_plural = "تصنيفات الأعمال"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Album(models.Model):
    profile = models.ForeignKey(ProfessionalProfile, on_delete=models.CASCADE, related_name="albums")
    title = models.CharField("اسم الألبوم", max_length=90)
    description = models.CharField("وصف", max_length=400, blank=True)
    category = models.ForeignKey(PortfolioCategory, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="التصنيف")
    match = models.ForeignKey("matches.Match", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="مباراة في تقسيمة")
    tournament = models.ForeignKey("tournaments.Tournament", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                   verbose_name="بطولة في تقسيمة")
    event_name = models.CharField("اسم الحدث", max_length=120, blank=True)
    event_date = models.DateField("تاريخ الحدث", null=True, blank=True)
    is_public = models.BooleanField("الألبوم ظاهر في ملفي", default=True)
    is_archived = models.BooleanField("مؤرشف", default=False)
    cover = models.ForeignKey("PortfolioItem", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "ألبوم"
        verbose_name_plural = "الألبومات"
        ordering = ["order", "-created_at"]

    def __str__(self):
        return self.title


class PortfolioItem(models.Model):
    profile = models.ForeignKey(ProfessionalProfile, on_delete=models.CASCADE, related_name="items")
    album = models.ForeignKey(Album, on_delete=models.SET_NULL, null=True, blank=True, related_name="items", verbose_name="الألبوم")
    original = models.ImageField(upload_to=photo_original_path, storage=private_storage, width_field="width", height_field="height")
    preview = models.ImageField(upload_to=photo_preview_path, storage=private_storage, blank=True)
    thumb = models.ImageField(upload_to=photo_thumb_path, storage=private_storage, blank=True)
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    title = models.CharField("العنوان", max_length=90, blank=True)
    description = models.CharField("الوصف", max_length=400, blank=True)
    category = models.ForeignKey(PortfolioCategory, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="التصنيف")
    match = models.ForeignKey("matches.Match", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="مباراة في تقسيمة")
    tournament = models.ForeignKey("tournaments.Tournament", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                   verbose_name="بطولة في تقسيمة")
    event_name = models.CharField("الحدث", max_length=120, blank=True)
    is_public = models.BooleanField("ظاهرة في ملفي", default=True)
    is_featured = models.BooleanField("صورة مميزة", default=False)
    is_archived = models.BooleanField("مؤرشفة", default=False)
    is_hidden_by_staff = models.BooleanField("أخفتها الإدارة", default=False)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "عمل في المعرض"
        verbose_name_plural = "أعمال المعرض"
        ordering = ["order", "-created_at"]
        indexes = [models.Index(fields=["profile", "is_public", "is_archived"])]

    def __str__(self):
        return self.title or f"صورة {self.pk}"


# ---------------------------------------------------------------- commentators

class CommentaryTest(models.Model):
    class TestKind(models.TextChoices):
        GOAL = "goal", "تعليق على هدف"
        EVENTS = "events", "أحداث مباراة"
        LIVE = "live", "تعليق مباشر"

    kind = models.CharField("نوع الاختبار", max_length=8, choices=TestKind.choices)
    title = models.CharField("العنوان", max_length=120)
    description = models.TextField("التعليمات", max_length=1200, blank=True)
    video = models.FileField("الفيديو", upload_to=test_video_path, storage=private_storage)
    video_duration = models.FloatField("مدة الفيديو بالثواني", validators=[MinValueValidator(3)])
    license_note = models.CharField("مصدر الفيديو وحقوق استخدامه", max_length=300)
    weights = models.JSONField("أوزان المعايير (اختياري)", default=dict, blank=True,
                               help_text='مثال: {"event_accuracy": 30, "timing": 20}. الفاضي يستخدم الأوزان الافتراضية.')
    pass_score = models.PositiveSmallIntegerField("درجة النجاح", default=70, validators=[MaxValueValidator(100)])
    timeline_verified = models.BooleanField("الخط الزمني للأحداث متحقق منه", default=False)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    verified_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField("منشور للمعلّقين", default=False)
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "اختبار تعليق"
        verbose_name_plural = "اختبارات التعليق"
        ordering = ["order", "kind", "title"]

    def __str__(self):
        return self.title

    @property
    def is_ready(self):
        return self.is_active and self.timeline_verified and self.events.exists()


class CommentaryEvent(models.Model):
    class EventKind(models.TextChoices):
        ATTACK = "attack", "بناء هجمة"
        CHANCE = "chance", "فرصة"
        GOAL = "goal", "هدف"
        SAVE = "save", "تصدي الحارس"
        MISS = "miss", "فرصة ضايعة"
        TACKLE = "tackle", "تدخل دفاعي"
        FOUL = "foul", "خطأ"
        CARD = "card", "بطاقة"
        CORNER = "corner", "ركنية"
        OFFSIDE = "offside", "تسلل"
        PENALTY = "penalty", "ركلة جزاء"

    test = models.ForeignKey(CommentaryTest, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField("الحدث", max_length=8, choices=EventKind.choices)
    at_seconds = models.FloatField("الثانية في الفيديو", validators=[MinValueValidator(0)])
    window_seconds = models.FloatField("مهلة الوصف بالثواني", default=6, validators=[MinValueValidator(1), MaxValueValidator(30)])
    description = models.CharField("وصف الحدث المتحقق منه", max_length=200)
    keywords = models.CharField("كلمات إضافية تدل عليه", max_length=200, blank=True, help_text="افصل بينها بفاصلة.")
    is_key = models.BooleanField("لحظة مهمة (تقيس سرعة رد الفعل)", default=False)

    class Meta:
        verbose_name = "حدث في الفيديو"
        verbose_name_plural = "أحداث الفيديو"
        ordering = ["test", "at_seconds"]

    def __str__(self):
        return f"{self.get_kind_display()} @ {self.at_seconds:g}s"


class Recording(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pro_recordings")
    test = models.ForeignKey(CommentaryTest, on_delete=models.PROTECT, null=True, blank=True, related_name="recordings",
                             verbose_name="الاختبار")
    audio = models.FileField(upload_to=recording_path, storage=private_storage)
    mime = models.CharField(max_length=60, blank=True)
    size = models.PositiveIntegerField(default=0)
    duration = models.FloatField("المدة بالثواني", default=0)
    video_offset = models.FloatField("بداية الفيديو داخل التسجيل (ثواني)", default=0)
    title = models.CharField("العنوان", max_length=90, blank=True)
    is_published = models.BooleanField("منشور في ملفي", default=False)
    consent_at = models.DateTimeField("وافق على شروط التسجيل")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "تسجيل صوتي"
        verbose_name_plural = "التسجيلات الصوتية"
        ordering = ["-created_at"]

    def __str__(self):
        return self.title or (self.test.title if self.test else f"تسجيل {self.pk}")

    @property
    def is_assessed(self):
        assessment = getattr(self, "assessment", None)
        return bool(assessment and assessment.status == Assessment.Status.COMPLETED)


class ReviewRequest(models.TextChoices):
    NONE = "", "—"
    REQUESTED = "requested", "طلب مراجعة بشرية"
    REVIEWED = "reviewed", "راجعتها الإدارة"


class Assessment(models.Model):
    """The automated assessment of one recording against its test's verified event timeline."""

    class Status(models.TextChoices):
        QUEUED = "queued", "في الطابور"
        PROCESSING = "processing", "جاري التقييم"
        COMPLETED = "completed", "اكتمل"
        NEEDS_REVIEW = "needs_review", "يحتاج مراجعة بشرية"
        UNAVAILABLE = "unavailable", "خدمة التقييم مو مفعّلة"
        FAILED = "failed", "ما اكتمل"

    recording = models.OneToOneField(Recording, on_delete=models.CASCADE, related_name="assessment")
    test = models.ForeignKey(CommentaryTest, on_delete=models.PROTECT, related_name="assessments")
    status = models.CharField("الحالة", max_length=12, choices=Status.choices, default=Status.QUEUED)
    stt_provider = models.CharField(max_length=60, blank=True)
    feedback_provider = models.CharField(max_length=60, blank=True)
    transcript = models.TextField(blank=True)
    words = models.JSONField(default=list, blank=True)
    features = models.JSONField(default=dict, blank=True)
    events = models.JSONField("نتيجة كل حدث", default=list, blank=True)
    scores = models.JSONField("درجات المعايير", default=dict, blank=True)
    weights = models.JSONField(default=dict, blank=True)
    overall = models.FloatField("الدرجة", null=True, blank=True)
    passed = models.BooleanField(null=True, blank=True)
    strengths = models.JSONField(default=list, blank=True)
    improvements = models.JSONField(default=list, blank=True)
    explanation = models.TextField(blank=True)
    failure_reason = models.CharField(max_length=300, blank=True)
    tries = models.PositiveSmallIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    review = models.CharField("المراجعة البشرية", max_length=10, choices=ReviewRequest.choices, default="", blank=True)
    review_reason = models.CharField("سبب طلب المراجعة", max_length=400, blank=True)
    review_note = models.TextField("رد المراجع", max_length=800, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "تقييم تعليق"
        verbose_name_plural = "تقييمات التعليق"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "started_at"])]

    def __str__(self):
        return f"{self.recording} — {self.get_status_display()}"

    @property
    def is_done(self):
        return self.status in (self.Status.COMPLETED, self.Status.NEEDS_REVIEW)


# ---------------------------------------------------------------- referees

class LawVersion(models.Model):
    """A Laws of the Game edition (IFAB). Questions and attempts keep the edition they were written and taken under."""

    name = models.CharField("الإصدار", max_length=40, unique=True, help_text="مثلاً: قوانين اللعبة 2025/26")
    effective_from = models.DateField("يسري من")
    source_url = models.URLField("رابط المصدر الرسمي (IFAB)", blank=True)
    notes = models.TextField("ملاحظات", max_length=1000, blank=True)
    is_current = models.BooleanField("الإصدار المعتمد حاليًا", default=False)
    is_outdated = models.BooleanField("إصدار قديم", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "إصدار قوانين اللعبة"
        verbose_name_plural = "إصدارات قوانين اللعبة"
        ordering = ["-effective_from"]
        constraints = [models.UniqueConstraint(fields=["is_current"], condition=Q(is_current=True), name="one_current_law_version")]

    def __str__(self):
        return self.name


class RefereeTopic(models.Model):
    name = models.CharField("الموضوع", max_length=60)
    slug = models.SlugField("المعرّف", max_length=40, unique=True, allow_unicode=True)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)
    reference_url = models.URLField("المرجع الرسمي (IFAB / FIFA)", blank=True,
                                    help_text="رابط نص القانون في الموقع الرسمي، يطلع للحكام مع كل سؤال من هالموضوع.")

    class Meta:
        verbose_name = "موضوع تحكيمي"
        verbose_name_plural = "مواضيع التحكيم"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class RefereeQuestion(models.Model):
    class QuestionKind(models.TextChoices):
        CHOICE = "choice", "اختيار من متعدد"
        VIDEO = "video", "قرار على فيديو"

    class Status(models.TextChoices):
        DRAFT = "draft", "مسودة"
        REVIEWED = "reviewed", "راجعه خبير"
        NEEDS_REVIEW = "needs_review", "يحتاج مراجعة بعد تغيير القانون"
        RETIRED = "retired", "موقوف"

    class Difficulty(models.IntegerChoices):
        EASY = 1, "سهل"
        MEDIUM = 2, "متوسط"
        HARD = 3, "متقدم"

    topic = models.ForeignKey(RefereeTopic, on_delete=models.PROTECT, related_name="questions", verbose_name="الموضوع")
    law_version = models.ForeignKey(LawVersion, on_delete=models.PROTECT, related_name="questions", verbose_name="إصدار القوانين")
    law_reference = models.CharField("المرجع في القوانين", max_length=120, help_text="مثلاً: القانون 11 — التسلل")
    kind = models.CharField("النوع", max_length=6, choices=QuestionKind.choices, default=QuestionKind.CHOICE)
    difficulty = models.PositiveSmallIntegerField("الصعوبة", choices=Difficulty.choices, default=Difficulty.MEDIUM)
    prompt = models.TextField("السؤال أو وصف الحالة", max_length=1500)
    video = models.FileField("فيديو الحالة", upload_to=test_video_path, storage=private_storage, blank=True)
    reference_explanation = models.TextField("الشرح المرجعي (كتبه خبير)", max_length=2000)
    key_points = models.TextField("النقاط اللي لازم يذكرها الحكم", max_length=1200, blank=True, help_text="نقطة في كل سطر.")
    is_ambiguous = models.BooleanField("حالة خلافية أو تحتاج زوايا ثانية", default=False)
    status = models.CharField("الحالة", max_length=12, choices=Status.choices, default=Status.DRAFT)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                    verbose_name="الخبير المراجع")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "سؤال تحكيم"
        verbose_name_plural = "بنك أسئلة التحكيم"
        ordering = ["topic", "difficulty", "pk"]
        indexes = [models.Index(fields=["status", "law_version", "kind"])]

    def __str__(self):
        return self.prompt[:70]

    @property
    def points(self):
        return [line.strip() for line in self.key_points.splitlines() if line.strip()]

    @property
    def correct_choice(self):
        return self.choices.filter(is_correct=True).first()


class RefereeChoice(models.Model):
    question = models.ForeignKey(RefereeQuestion, on_delete=models.CASCADE, related_name="choices")
    text = models.CharField("الخيار أو القرار", max_length=200)
    is_correct = models.BooleanField("الإجابة الصحيحة", default=False)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "خيار"
        verbose_name_plural = "الخيارات"
        ordering = ["order", "pk"]

    def __str__(self):
        return self.text


class RefereeTest(models.Model):
    class Level(models.TextChoices):
        LAWS = "laws", "معرفة القوانين"
        VIDEO = "video", "قرارات على فيديو"
        ADVANCED = "advanced", "تحكيم متقدم"

    title = models.CharField("العنوان", max_length=120)
    level = models.CharField("المستوى", max_length=8, choices=Level.choices)
    description = models.TextField("الوصف", max_length=1000, blank=True)
    topics = models.ManyToManyField(RefereeTopic, verbose_name="المواضيع")
    law_version = models.ForeignKey(LawVersion, on_delete=models.PROTECT, related_name="tests", verbose_name="إصدار القوانين")
    question_count = models.PositiveSmallIntegerField("عدد الأسئلة", default=10, validators=[MinValueValidator(1), MaxValueValidator(60)])
    time_limit_minutes = models.PositiveSmallIntegerField("الوقت بالدقائق", null=True, blank=True)
    pass_score = models.PositiveSmallIntegerField("درجة النجاح", default=70, validators=[MaxValueValidator(100)])
    is_active = models.BooleanField("منشور للحكام", default=False)
    role = models.ForeignKey(Specialty, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                             limit_choices_to={"group": "role"}, verbose_name="مجال الاعتماد",
                             help_text="لو اختاره الحكم وقت التسجيل، يطلع له هالاختبار عشان يتعمد فيه.")
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "اختبار تحكيم"
        verbose_name_plural = "اختبارات التحكيم"
        ordering = ["order", "level", "title"]

    def __str__(self):
        return self.title

    @property
    def kinds(self):
        if self.level == self.Level.LAWS:
            return [RefereeQuestion.QuestionKind.CHOICE]
        if self.level == self.Level.VIDEO:
            return [RefereeQuestion.QuestionKind.VIDEO]
        return [RefereeQuestion.QuestionKind.CHOICE, RefereeQuestion.QuestionKind.VIDEO]

    def pool(self):
        questions = RefereeQuestion.objects.filter(
            status=RefereeQuestion.Status.REVIEWED, law_version=self.law_version, topic__in=self.topics.all(), kind__in=self.kinds,
        )
        if self.level == self.Level.ADVANCED:
            questions = questions.filter(difficulty=RefereeQuestion.Difficulty.HARD)
        return questions.distinct()


class RefereeAttempt(models.Model):
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "قيد الحل"
        GRADING = "grading", "جاري التصحيح"
        COMPLETED = "completed", "اكتمل"
        NEEDS_REVIEW = "needs_review", "يحتاج مراجعة بشرية"
        EXPIRED = "expired", "انتهى الوقت"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="referee_attempts")
    test = models.ForeignKey(RefereeTest, on_delete=models.PROTECT, related_name="attempts")
    law_version = models.ForeignKey(LawVersion, on_delete=models.PROTECT, related_name="attempts")
    status = models.CharField("الحالة", max_length=12, choices=Status.choices, default=Status.IN_PROGRESS)
    started_at = models.DateTimeField(auto_now_add=True)
    deadline = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    score = models.FloatField(null=True, blank=True)
    passed = models.BooleanField(null=True, blank=True)
    is_public = models.BooleanField("ظاهر في ملفي", default=False)
    review = models.CharField("المراجعة البشرية", max_length=10, choices=ReviewRequest.choices, default="", blank=True)
    review_reason = models.CharField("سبب طلب المراجعة", max_length=400, blank=True)
    review_note = models.TextField("رد المراجع", max_length=800, blank=True)

    class Meta:
        verbose_name = "محاولة اختبار تحكيم"
        verbose_name_plural = "محاولات اختبارات التحكيم"
        ordering = ["-started_at"]
        constraints = [models.UniqueConstraint(fields=["user", "test"], condition=Q(status="in_progress"), name="one_open_attempt_per_test")]

    def __str__(self):
        return f"{self.user} — {self.test}"


class RefereeAnswer(models.Model):
    class Verdict(models.TextChoices):
        CORRECT = "correct", "صحيح"
        PARTIAL = "partial", "صحيح جزئيًا"
        INCORRECT = "incorrect", "غلط"
        UNCERTAIN = "uncertain", "غير مؤكد"
        AMBIGUOUS = "ambiguous", "حالة خلافية"
        UNANSWERED = "unanswered", "ما جاوب"

    attempt = models.ForeignKey(RefereeAttempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(RefereeQuestion, on_delete=models.PROTECT, related_name="answers")
    order = models.PositiveSmallIntegerField(default=0)
    choice = models.ForeignKey(RefereeChoice, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    explanation = models.TextField("شرح الحكم", max_length=1500, blank=True)
    decision_correct = models.BooleanField(null=True, blank=True)
    explanation_score = models.FloatField(null=True, blank=True)
    score = models.FloatField(null=True, blank=True)
    verdict = models.CharField(max_length=10, choices=Verdict.choices, blank=True)
    feedback = models.JSONField(default=dict, blank=True)
    needs_review = models.BooleanField(default=False)
    graded_by = models.CharField(max_length=20, blank=True)

    class Meta:
        verbose_name = "إجابة"
        verbose_name_plural = "الإجابات"
        ordering = ["attempt", "order"]
        constraints = [models.UniqueConstraint(fields=["attempt", "question"], name="one_answer_per_question")]


# ---------------------------------------------------------------- badges

class BadgeDefinition(models.Model):
    """An internal KAMMELNA skill badge. Never an official IFAB, federation or broadcasting qualification."""

    slug = models.SlugField("المعرّف", max_length=40, unique=True, allow_unicode=True)
    name = models.CharField("اسم الشارة", max_length=60)
    kind = models.CharField("للـ", max_length=14, choices=[(Kind.COMMENTATOR, "معلّقين"), (Kind.REFEREE, "حكام")])
    category = models.CharField("التصنيف", max_length=60, blank=True)
    description = models.CharField("الوصف", max_length=300)
    icon = models.CharField("أيقونة", max_length=4, default="★")
    commentary_test = models.ForeignKey(CommentaryTest, on_delete=models.PROTECT, null=True, blank=True, related_name="badges",
                                        verbose_name="اختبار التعليق المطلوب")
    referee_test = models.ForeignKey(RefereeTest, on_delete=models.PROTECT, null=True, blank=True, related_name="badges",
                                     verbose_name="اختبار التحكيم المطلوب")
    topic = models.ForeignKey(RefereeTopic, on_delete=models.PROTECT, null=True, blank=True, verbose_name="موضوع محدد داخل الاختبار",
                              help_text="لو حددته، الدرجة تنحسب من أسئلة هالموضوع بس.")
    min_questions = models.PositiveSmallIntegerField("أقل عدد أسئلة من الموضوع", default=3)
    pass_score = models.PositiveSmallIntegerField("الدرجة المطلوبة", default=80, validators=[MaxValueValidator(100)])
    validity_days = models.PositiveIntegerField("صالحة لكم يوم (فاضي = دائمة)", null=True, blank=True)
    is_active = models.BooleanField("مفعّلة", default=True)

    class Meta:
        verbose_name = "تعريف شارة"
        verbose_name_plural = "تعريفات الشارات"
        ordering = ["kind", "name"]
        constraints = [models.CheckConstraint(
            condition=(Q(commentary_test__isnull=False, referee_test__isnull=True) | Q(commentary_test__isnull=True, referee_test__isnull=False)),
            name="badge_needs_exactly_one_test")]

    def __str__(self):
        return self.name


class BadgeAward(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "فعّالة"
        OUTDATED = "outdated", "قديمة (تغيّرت القوانين)"
        EXPIRED = "expired", "انتهت صلاحيتها"
        REVOKED = "revoked", "سحبتها الإدارة"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="badge_awards")
    badge = models.ForeignKey(BadgeDefinition, on_delete=models.PROTECT, related_name="awards")
    score = models.FloatField()
    law_version = models.ForeignKey(LawVersion, on_delete=models.PROTECT, null=True, blank=True, related_name="badge_awards")
    assessment = models.ForeignKey(Assessment, on_delete=models.SET_NULL, null=True, blank=True, related_name="badge_awards")
    attempt = models.ForeignKey(RefereeAttempt, on_delete=models.SET_NULL, null=True, blank=True, related_name="badge_awards")
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.ACTIVE)
    status_note = models.CharField("سبب الحالة", max_length=200, blank=True)
    awarded_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    is_public = models.BooleanField("ظاهرة في ملفي", default=False)

    class Meta:
        verbose_name = "شارة ممنوحة"
        verbose_name_plural = "الشارات الممنوحة"
        ordering = ["-awarded_at"]
        constraints = [models.UniqueConstraint(fields=["user", "badge"], condition=Q(status="active"), name="one_active_award_per_badge")]

    def __str__(self):
        return f"{self.badge} — {self.user}"


# ---------------------------------------------------------------- hiring and reviews

class ServiceType(models.TextChoices):
    PHOTO_MATCH = "photo_match", "تصوير مباراة"
    PHOTO_TOURNAMENT = "photo_tournament", "تصوير بطولة"
    PHOTO_TRAINING = "photo_training", "تصوير تمرين"
    PHOTO_PORTRAIT = "photo_portrait", "صور شخصية للاعب"
    PHOTO_TEAM = "photo_team", "صورة الفريق"
    PHOTO_EVENT = "photo_event", "تصوير حدث رياضي"
    COMMENTARY_MATCH = "comm_match", "تعليق على مباراة"
    COMMENTARY_TOURNAMENT = "comm_tournament", "تعليق على بطولة"
    COMMENTARY_SUMMARY = "comm_summary", "ملخص بصوت المعلّق"
    REFEREE_MAIN = "ref_main", "حكم ساحة"
    REFEREE_ASSISTANT = "ref_assistant", "حكم مساعد"
    REFEREE_FOURTH = "ref_fourth", "حكم رابع"


SERVICE_TYPES = {
    Kind.PHOTOGRAPHER: ["photo_match", "photo_tournament", "photo_training", "photo_portrait", "photo_team", "photo_event"],
    Kind.COMMENTATOR: ["comm_match", "comm_tournament", "comm_summary"],
    Kind.REFEREE: ["ref_main", "ref_assistant", "ref_fourth"],
}


class ProRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "بانتظار الرد"
        ACCEPTED = "accepted", "مقبول"
        DECLINED = "declined", "مرفوض"
        CANCELLED = "cancelled", "ملغي"
        COMPLETED = "completed", "مكتمل"

    profile = models.ForeignKey(ProfessionalProfile, on_delete=models.PROTECT, related_name="requests")
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pro_requests_sent")
    service_type = models.CharField("نوع الخدمة", max_length=16, choices=ServiceType.choices)
    match = models.ForeignKey("matches.Match", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="مباراة من مبارياتك")
    tournament = models.ForeignKey("tournaments.Tournament", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                   verbose_name="بطولة من بطولاتك")
    starts_at = models.DateTimeField("الموعد")
    ends_at = models.DateTimeField("ينتهي", null=True, blank=True)
    venue = models.CharField("المكان", max_length=160, blank=True)
    description = models.TextField("وش تحتاج بالضبط؟", max_length=1000)
    agreed_price = models.DecimalField("السعر المتفق عليه (ر.س)", max_digits=8, decimal_places=2, null=True, blank=True,
                                       validators=[MinValueValidator(0)])
    requester_contact = models.CharField("طريقة التواصل معك", max_length=160, blank=True,
                                         help_text="ما تطلع له إلا بعد ما يقبل.")
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.PENDING)
    professional_note = models.CharField("رده", max_length=300, blank=True)
    cancel_reason = models.CharField("سبب الإلغاء", max_length=300, blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "طلب طاقم"
        verbose_name_plural = "طلبات الطاقم"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["profile", "status"]), models.Index(fields=["requester", "status"])]

    def __str__(self):
        return f"{self.get_service_type_display()} — {self.profile}"

    def get_absolute_url(self):
        return reverse("professionals:request", args=[self.pk])

    @property
    def is_open(self):
        return self.status in (self.Status.PENDING, self.Status.ACCEPTED)


class ProReview(models.Model):
    request = models.OneToOneField(ProRequest, on_delete=models.CASCADE, related_name="review")
    profile = models.ForeignKey(ProfessionalProfile, on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pro_reviews")
    rating = models.PositiveSmallIntegerField("التقييم", validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField("رأيك", max_length=800, blank=True)
    is_hidden = models.BooleanField("مخفي", default=False)
    report_reason = models.CharField("سبب البلاغ", max_length=300, blank=True)
    reported_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "تقييم طاقم"
        verbose_name_plural = "تقييمات الطاقم"
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=Q(rating__gte=1, rating__lte=5), name="pro_rating_1_to_5")]

    def __str__(self):
        return f"{self.rating}★ — {self.profile}"


class RefereeLicense(models.Model):
    """A referee's certificate in one field (centre, assistant, fourth official, VAR): one row per referee and field.

    The certificate is issued the moment the referee passes that field's test, with no wait for staff. An attempt
    with open answers waits "under review" until staff finish grading it, then the certificate is issued if it passed.
    Staff can revoke a certificate and issue it again from the admin."""

    class Status(models.TextChoices):
        TEST = "test", "بانتظار الاختبار"
        REVIEW = "review", "تحت الإجراء"
        APPROVED = "approved", "الشهادة صادرة"
        REJECTED = "rejected", "الشهادة مسحوبة"

    profile = models.ForeignKey(ProfessionalProfile, on_delete=models.CASCADE, related_name="licenses", verbose_name="ملف الحكم")
    test = models.ForeignKey(RefereeTest, on_delete=models.PROTECT, related_name="licenses", verbose_name="مجال الاعتماد (اختباره)")
    attempt = models.ForeignKey(RefereeAttempt, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="المحاولة")
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.TEST)
    note = models.CharField("ملاحظة الإدارة للحكم", max_length=300, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                   verbose_name="قرّرها")
    decided_at = models.DateTimeField("تاريخ القرار", null=True, blank=True)
    number = models.CharField("رقم الشهادة", max_length=24, unique=True, null=True, blank=True)
    issued_at = models.DateTimeField("تاريخ إصدار الشهادة", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "شهادة حكم"
        verbose_name_plural = "شهادات الحكام"
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["status"])]
        constraints = [models.UniqueConstraint(fields=["profile", "test"], name="one_certificate_per_field")]

    def __str__(self):
        return f"{self.profile.display_name} — {self.test}"

    @property
    def passed(self):
        return bool(self.attempt and self.attempt.passed)

    def get_certificate_url(self):
        return reverse("professionals:certificate", args=[self.number]) if self.number else ""
