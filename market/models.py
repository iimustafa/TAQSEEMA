"""The sports services marketplace (السوق الرياضي): listings, booking requests, quotes and reviews.

One Taqseema account can offer several services. A photographer, commentator or referee listing links to the
account's crew profile (professionals.ProfessionalProfile), so portfolio, voice samples, badges and verified
qualifications are shown from there and never copied. Payments are not processed on Taqseema: a booking ends at an
agreed price that both sides confirmed, and the money is settled between them.
"""
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import SAUDI_CITIES


class Category(models.TextChoices):
    PHOTOGRAPHER = "photographer", "مصور رياضي"
    REFEREE = "referee", "حكم"
    COMMENTATOR = "commentator", "معلّق"
    KIT_DESIGNER = "kit_designer", "مصمم أطقم"
    OTHER = "other", "خدمات ثانية"


CATEGORY_ICONS = {"photographer": "◎", "referee": "⚑", "commentator": "🎙", "kit_designer": "✂", "other": "✦"}
# Categories that are the same thing as a crew profile kind in the professionals app.
CREW_CATEGORIES = ("photographer", "commentator", "referee")
# One person can't be in two places: a confirmed booking blocks overlapping ones in these categories.
EXCLUSIVE_CATEGORIES = ("photographer", "commentator", "referee")


class Pricing(models.TextChoices):
    FIXED = "fixed", "سعر ثابت"
    FROM = "from", "يبدأ من"
    QUOTE = "quote", "حسب الطلب"


class Unit(models.TextChoices):
    MATCH = "match", "للمباراة"
    HOUR = "hour", "للساعة"
    DAY = "day", "لليوم"
    EVENT = "event", "للفعالية"
    ITEM = "item", "للقطعة"
    PROJECT = "project", "للطلب"


# Which price units make sense per category (the listing form only offers these).
UNITS_BY_CATEGORY = {
    "photographer": ["match", "hour", "event", "project"],
    "commentator": ["match", "hour", "event"],
    "referee": ["match", "hour", "day", "event"],
    "kit_designer": ["project", "item"],
    "other": [u for u, _ in Unit.choices],
}

WEEKDAYS = [(0, "الاثنين"), (1, "الثلاثاء"), (2, "الأربعاء"), (3, "الخميس"), (4, "الجمعة"), (5, "السبت"), (6, "الأحد")]

KIT_TYPES = [("home", "طقم أساسي"), ("away", "طقم احتياطي"), ("third", "طقم ثالث"), ("training", "طقم تمارين"), ("goalkeeper", "طقم حارس")]
SPORTS = [("football", "كرة قدم")]  # football pitches only
PITCH_SIZES = [("5", "خماسي"), ("6", "سداسي"), ("7", "سباعي"), ("8", "ثماني"), ("11", "ملعب كامل")]

# What each kind of service can offer. Keys are stored in Service.features; the listing form shows only the
# options of the chosen category.
FEATURES = {
    "referee": [("center", "حكم ساحة"), ("assistants", "حكام مساعدين"), ("fourth", "حكم رابع"),
                ("cards", "معي صافرة وكروت"), ("report", "أكتب تقرير المباراة")],
    "commentator": [("venue", "تعليق مباشر في الملعب"), ("video", "تعليق على فيديو المباراة"), ("stream", "تعليق لبث مباشر"),
                    ("own_sound", "معي سماعات ومايك"), ("english", "أعلّق بالإنجليزي")],
    "photographer": [("photos", "صور"), ("video", "فيديو كامل"), ("highlights", "ملخص أهداف"), ("live", "بث مباشر"),
                     ("drone", "تصوير درون"), ("edited", "صور معدّلة")],
    "kit_designer": [("design", "تصميم فقط"), ("production", "تصميم وتنفيذ"), ("names", "أسماء وأرقام اللاعبين"),
                     ("logo", "تصميم شعار الفريق"), ("mockup", "معاينة على الطقم قبل التنفيذ")],
}
FEATURE_TITLES = {"referee": "وش تقدّم في التحكيم", "commentator": "نوع التعليق", "photographer": "وش تصوّر",
                  "kit_designer": "وش يشمل شغلك"}

# The optional parts of the listing form that each category uses; anything else is cleared on save.
CATEGORY_FIELDS = {
    "referee": {"duration_minutes", "sport_choices", "pitch_choices", "feature_choices", "day_choices"},
    "commentator": {"duration_minutes", "sport_choices", "pitch_choices", "feature_choices", "day_choices"},
    "photographer": {"duration_minutes", "delivery_days", "photos_count", "sport_choices", "pitch_choices", "feature_choices",
                     "day_choices"},
    "kit_designer": {"delivery_days", "revisions", "kit_type_choices", "sport_choices", "feature_choices"},
    "other": {"duration_minutes", "delivery_days", "day_choices"},
}


class ServiceQuerySet(models.QuerySet):
    def active(self):
        """What the public sees: published listings of active accounts."""
        return self.filter(status=Service.Status.PUBLISHED, provider__is_active=True)


class Service(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "مسودة"
        PUBLISHED = "published", "معروضة"
        PAUSED = "paused", "موقفة مؤقتًا"
        ARCHIVED = "archived", "مؤرشفة"

    Unit = Unit  # kept reachable as Service.Unit
    Pricing = Pricing

    provider = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="services", verbose_name="مقدم الخدمة")
    pro_profile = models.ForeignKey("professionals.ProfessionalProfile", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="listings", verbose_name="ملفه في طاقم المباريات")
    category = models.CharField("نوع الخدمة", max_length=14, choices=Category.choices)
    title = models.CharField("اسم الخدمة", max_length=90)
    description = models.TextField("وصف الخدمة", max_length=1200)
    city = models.CharField("المدينة", max_length=60, choices=[(c, c) for c in SAUDI_CITIES])
    service_area = models.CharField("مدن ثانية تخدمها", max_length=300, blank=True, help_text="افصل بينها بفاصلة.")
    pricing = models.CharField("طريقة التسعير", max_length=6, choices=Pricing.choices, default=Pricing.FIXED)
    price = models.DecimalField("السعر (ر.س)", max_digits=8, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)],
                                help_text="اتركه فاضي لو السعر حسب الطلب.")
    unit = models.CharField("السعر", max_length=8, choices=Unit.choices, default=Unit.MATCH)
    duration_minutes = models.PositiveSmallIntegerField("المدة المتوقعة (دقيقة)", null=True, blank=True,
                                                        validators=[MinValueValidator(15), MaxValueValidator(24 * 60)])
    delivery_days = models.PositiveSmallIntegerField("التسليم خلال (يوم)", null=True, blank=True, validators=[MaxValueValidator(90)])
    photos_count = models.PositiveSmallIntegerField("عدد الصور", null=True, blank=True, validators=[MaxValueValidator(2000)])
    revisions = models.PositiveSmallIntegerField("عدد التعديلات", null=True, blank=True, validators=[MaxValueValidator(20)])
    # Sets stored as ",a,b," so discovery can filter them with a plain LIKE on every database.
    kit_types = models.CharField("أنواع الأطقم", max_length=80, blank=True, default="")
    features = models.CharField("وش تقدّم", max_length=160, blank=True, default="")
    pitch_sizes = models.CharField("أحجام الملاعب", max_length=30, blank=True, default="")
    sports = models.CharField("الرياضات", max_length=40, blank=True, default="")
    available_days = models.CharField("الأيام المتاحة", max_length=20, blank=True, default="", help_text="فاضي = كل الأيام.")
    image = models.ImageField("صورة", upload_to="services/", blank=True)
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.PUBLISHED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ServiceQuerySet.as_manager()

    class Meta:
        verbose_name = "خدمة"
        verbose_name_plural = "الخدمات"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "category", "city"]), models.Index(fields=["provider", "status"])]
        constraints = [
            models.CheckConstraint(condition=Q(pricing="quote") | Q(price__isnull=False), name="service_priced_unless_quote"),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("market:detail", args=[self.pk])

    @property
    def icon(self):
        return CATEGORY_ICONS.get(self.category, "✦")

    @property
    def is_active(self):
        return self.status == self.Status.PUBLISHED

    @property
    def is_exclusive(self):
        return self.category in EXCLUSIVE_CATEGORIES

    @property
    def price_label(self):
        if self.pricing == Pricing.QUOTE or self.price is None:
            return "السعر حسب الطلب"
        amount = f"{self.price.normalize():f}"
        prefix = "يبدأ من " if self.pricing == Pricing.FROM else ""
        return f"{prefix}{amount} ر.س {self.get_unit_display()}"

    @property
    def needs_quote(self):
        """The final price is set by the provider for each request."""
        return self.pricing != Pricing.FIXED or self.price is None

    @property
    def area_list(self):
        return [self.city, *[c.strip() for c in self.service_area.split(",") if c.strip() and c.strip() != self.city]]

    @staticmethod
    def pack(values):
        values = [str(v) for v in values if str(v)]
        return f",{','.join(values)}," if values else ""

    @staticmethod
    def unpack(text):
        return [v for v in (text or "").split(",") if v]

    @property
    def kit_type_list(self):
        return self.unpack(self.kit_types)

    @property
    def sport_list(self):
        return self.unpack(self.sports)

    @property
    def day_list(self):
        return [int(d) for d in self.unpack(self.available_days) if d.isdigit()]

    def features_display(self):
        names = dict(FEATURES.get(self.category, []))
        return [names[k] for k in self.unpack(self.features) if k in names]

    def features_title(self):
        return FEATURE_TITLES.get(self.category, "وش تقدّم")

    def pitch_sizes_display(self):
        names = dict(PITCH_SIZES)
        return [names[k] for k in self.unpack(self.pitch_sizes) if k in names]

    def kit_types_display(self):
        names = dict(KIT_TYPES)
        return [names[k] for k in self.kit_type_list if k in names]

    def sports_display(self):
        names = dict(SPORTS)
        return [names[k] for k in self.sport_list if k in names]

    def available_days_display(self):
        names = dict(WEEKDAYS)
        return [names[d] for d in sorted(self.day_list) if d in names]

    def works_on(self, day):
        days = self.day_list
        return not days or day.weekday() in days


def service_image_path(instance, filename):
    import uuid

    return f"services/gallery/{uuid.uuid4().hex}.jpg"


class ServiceImage(models.Model):
    """Samples of the provider's work for one listing (a jersey designer's portfolio, a photography package...)."""

    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to=service_image_path)
    caption = models.CharField("وصف", max_length=120, blank=True)
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "صورة خدمة"
        verbose_name_plural = "صور الخدمات"
        ordering = ["order", "pk"]


class ServiceOption(models.Model):
    """An add-on the customer can pick, e.g. "مونتاج فيديو ملخص" for 150 SAR. No price means it's quoted."""

    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="options")
    name = models.CharField("الإضافة", max_length=80)
    price = models.DecimalField("سعرها (ر.س)", max_digits=8, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "إضافة"
        verbose_name_plural = "الإضافات"
        ordering = ["pk"]

    def __str__(self):
        return self.name

    @property
    def label(self):
        return f"{self.name} (+{self.price.normalize():f} ر.س)" if self.price is not None else f"{self.name} (حسب الطلب)"


class BlockedDay(models.Model):
    """A day the provider isn't taking any work."""

    provider = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocked_days")
    day = models.DateField("اليوم")
    note = models.CharField("ملاحظة", max_length=80, blank=True)

    class Meta:
        verbose_name = "يوم مو متاح"
        verbose_name_plural = "أيام مو متاحة"
        ordering = ["day"]
        constraints = [models.UniqueConstraint(fields=["provider", "day"], name="one_block_per_day")]


class ServiceRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "بانتظار الرد"
        QUOTED = "quoted", "بانتظار موافقتك على العرض"
        ACCEPTED = "accepted", "مقبول، بانتظار تأكيدك"
        CONFIRMED = "confirmed", "مؤكد"
        IN_PROGRESS = "in_progress", "جاري التنفيذ"
        DECLINED = "declined", "مرفوض"
        COMPLETED = "completed", "مكتمل"
        CANCELLED = "cancelled", "ملغي"

    OPEN = ("pending", "quoted", "accepted", "confirmed", "in_progress")
    BOOKED = ("confirmed", "in_progress")

    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="requests")
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="service_requests")
    needed_on = models.DateField("متى تحتاجها؟")
    start_time = models.TimeField("الساعة", null=True, blank=True)
    duration_minutes = models.PositiveSmallIntegerField("المدة (دقيقة)", null=True, blank=True,
                                                        validators=[MinValueValidator(15), MaxValueValidator(24 * 60)])
    location = models.CharField("المكان", max_length=160, blank=True)
    match = models.ForeignKey("matches.Match", on_delete=models.SET_NULL, null=True, blank=True, related_name="service_requests",
                              verbose_name="مباراة من مبارياتك")
    tournament = models.ForeignKey("tournaments.Tournament", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="service_requests", verbose_name="بطولة من بطولاتك")
    design = models.ForeignKey("kits.JerseyDesign", on_delete=models.SET_NULL, null=True, blank=True, related_name="service_requests",
                               verbose_name="تصميم من تصاميمك")
    design_snapshot = models.JSONField(null=True, blank=True, editable=False)  # the design as it was sent to the designer
    details = models.TextField("وش تحتاج بالضبط؟", max_length=800)
    options = models.ManyToManyField(ServiceOption, blank=True, related_name="requests", verbose_name="الإضافات")
    estimated_price = models.DecimalField("السعر التقديري (ر.س)", max_digits=9, decimal_places=2, null=True, blank=True, editable=False)
    agreed_price = models.DecimalField("السعر المتفق عليه (ر.س)", max_digits=9, decimal_places=2, null=True, blank=True, editable=False)
    status = models.CharField("الحالة", max_length=12, choices=Status.choices, default=Status.PENDING)
    provider_note = models.CharField("رد مقدم الخدمة", max_length=300, blank=True)
    cancel_reason = models.CharField("سبب الإلغاء", max_length=300, blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reminded_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "طلب خدمة"
        verbose_name_plural = "طلبات الخدمات"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["service", "status"]), models.Index(fields=["requester", "status"]),
                   models.Index(fields=["status", "needed_on"])]

    def __str__(self):
        return f"{self.requester} — {self.service}"

    def get_absolute_url(self):
        return reverse("market:request", args=[self.pk])

    @property
    def provider(self):
        return self.service.provider

    @property
    def is_open(self):
        return self.status in self.OPEN

    @property
    def starts_at(self):
        moment = datetime.combine(self.needed_on, self.start_time or time(0))
        return timezone.make_aware(moment) if timezone.is_naive(moment) else moment

    @property
    def ends_at(self):
        minutes = self.duration_minutes or self.service.duration_minutes or (60 if self.start_time else 24 * 60)
        return self.starts_at + timedelta(minutes=minutes)

    @property
    def price_for_display(self):
        return self.agreed_price if self.agreed_price is not None else self.estimated_price

    def can_view(self, user):
        return user.is_authenticated and (user.pk in (self.requester_id, self.service.provider_id) or user.is_staff)


class ServiceQuote(models.Model):
    """A price (and maybe another date) the provider offers; the customer accepts or turns it down."""

    class Status(models.TextChoices):
        SENT = "sent", "مرسل"
        ACCEPTED = "accepted", "مقبول"
        REJECTED = "rejected", "مرفوض"
        WITHDRAWN = "withdrawn", "ملغي"

    request = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name="quotes")
    price = models.DecimalField("السعر (ر.س)", max_digits=9, decimal_places=2, validators=[MinValueValidator(0)])
    proposed_day = models.DateField("يوم ثاني تقترحه", null=True, blank=True)
    proposed_time = models.TimeField("الساعة", null=True, blank=True)
    note = models.CharField("ملاحظة", max_length=400, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.SENT)
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "عرض سعر"
        verbose_name_plural = "عروض الأسعار"
        ordering = ["-created_at"]


class RequestEvent(models.Model):
    """The booking's history: every status change and who made it."""

    request = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name="events")
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    action = models.CharField(max_length=20)
    from_status = models.CharField(max_length=12, blank=True)
    to_status = models.CharField(max_length=12, blank=True)
    note = models.CharField(max_length=400, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    LABELS = {
        "created": "انرسل الطلب", "accepted": "مقدم الخدمة قبل", "declined": "مقدم الخدمة اعتذر", "quoted": "وصل عرض سعر",
        "quote_accepted": "العميل قبل العرض", "quote_rejected": "العميل رفض العرض", "confirmed": "انأكد الحجز",
        "started": "بدأ التنفيذ", "completed": "اكتملت الخدمة", "cancelled": "انلغى الطلب", "revision": "طلب تعديل على التصميم",
        "design_sent": "انرسل التصميم المعدّل", "event_changed": "تغيّر موعد الفعالية", "event_cancelled": "انلغت الفعالية",
    }

    class Meta:
        ordering = ["at", "pk"]

    @property
    def label(self):
        return self.LABELS.get(self.action, self.action)


class ServiceReview(models.Model):
    """A customer's rating of a completed booking. One per booking."""

    request = models.OneToOneField(ServiceRequest, on_delete=models.CASCADE, related_name="review")
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="reviews")
    provider = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="service_reviews_received")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="service_reviews_written")
    rating = models.PositiveSmallIntegerField("التقييم", validators=[MinValueValidator(1), MaxValueValidator(5)])
    quality = models.PositiveSmallIntegerField("جودة الشغل", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)])
    punctuality = models.PositiveSmallIntegerField("الالتزام بالموعد", null=True, blank=True,
                                                   validators=[MinValueValidator(1), MaxValueValidator(5)])
    communication = models.PositiveSmallIntegerField("التواصل", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField("رأيك", max_length=800, blank=True)
    response = models.CharField("رد مقدم الخدمة", max_length=500, blank=True)
    is_hidden = models.BooleanField("مخفي", default=False)
    report_reason = models.CharField("سبب البلاغ", max_length=300, blank=True)
    reported_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "تقييم خدمة"
        verbose_name_plural = "تقييمات الخدمات"
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=Q(rating__gte=1, rating__lte=5), name="service_rating_1_to_5")]
