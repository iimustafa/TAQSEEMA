from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse

from accounts.models import SAUDI_CITIES, Profile

# The hard ceiling on any squad; each team picks its own size below it.
SQUAD_LIMIT = 30


class Sport(models.TextChoices):
    # Taqseema is for football pitches only (no indoor futsal halls).
    FOOTBALL = "football", "كرة قدم"


class Formation(models.TextChoices):
    F442 = "4-4-2", "4-4-2"
    F433 = "4-3-3", "4-3-3"
    F4231 = "4-2-3-1", "4-2-3-1"
    F352 = "3-5-2", "3-5-2"
    F343 = "3-4-3", "3-4-3"
    F532 = "5-3-2", "5-3-2"
    F121 = "1-2-1", "1-2-1 (خماسي)"
    F22 = "2-2", "2-2 (خماسي)"
    F231 = "2-3-1", "2-3-1 (سباعي)"
    F321 = "3-2-1", "3-2-1 (سباعي)"


class TeamQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)

    def listed(self):
        """Teams anyone can find: active and public."""
        return self.filter(is_active=True, is_public=True)

    def visible_to(self, user):
        if user.is_authenticated and user.is_staff:
            return self
        if user.is_authenticated:
            return self.filter(Q(is_public=True) | Q(memberships__player=user)).distinct()
        return self.filter(is_public=True)


class Team(models.Model):
    name = models.CharField("اسم الفريق", max_length=60, unique=True, error_messages={"unique": "فيه فريق بهالاسم، اختر اسم ثاني."})
    sport = models.CharField("الرياضة", max_length=10, choices=Sport.choices, default=Sport.FOOTBALL)
    city = models.CharField("المدينة", max_length=60, choices=[(c, c) for c in SAUDI_CITIES])
    # The captain is the team's accountable owner: the one account that can always manage it. Exactly one at a time;
    # the matching membership carries role=captain. Vice captains are memberships with role=vice.
    captain = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="captained_teams", verbose_name="القائد")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                   verbose_name="المؤسس")
    description = models.TextField("نبذة عن الفريق", max_length=500, blank=True)
    logo = models.ImageField("شعار الفريق", upload_to="teams/", blank=True)
    cover = models.ImageField("صورة الغلاف", upload_to="teams/covers/", blank=True)
    formation = models.CharField("التشكيلة المفضلة", max_length=8, choices=Formation.choices, blank=True)
    play_style = models.CharField("أسلوب اللعب", max_length=80, blank=True, help_text="مثلاً: ضغط عالي، استحواذ، مرتدات")
    wanted_positions = models.JSONField("المراكز اللي يحتاجها الفريق", default=list, blank=True)
    max_members = models.PositiveSmallIntegerField(
        "أقصى عدد لاعبين", default=SQUAD_LIMIT, validators=[MinValueValidator(5), MaxValueValidator(SQUAD_LIMIT)],
    )
    is_open = models.BooleanField("أي لاعب يقدر ينضم بدون دعوة", default=False)
    is_public = models.BooleanField("الفريق ظاهر للكل", default=True,
                                    help_text="لو قفلته، تفاصيل الفريق وأعضاؤه تظهر لأعضائه بس.")
    is_active = models.BooleanField("الفريق نشط", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TeamQuerySet.as_manager()

    class Meta:
        verbose_name = "فريق"
        verbose_name_plural = "الفرق"
        ordering = ["name"]
        indexes = [models.Index(fields=["is_active", "is_public", "city"])]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("teams:detail", args=[self.pk])

    @property
    def initials(self):
        return "".join(w[0] for w in self.name.split()[:2]) or "ف"

    @property
    def wanted_positions_display(self):
        labels = dict(Profile.Position.choices)
        return [labels[p] for p in self.wanted_positions or [] if p in labels]

    def membership_of(self, user):
        if not user.is_authenticated:
            return None
        return self.memberships.filter(player=user).first()

    def is_member(self, user):
        return user.is_authenticated and self.memberships.filter(player=user).exists()

    def is_captain(self, user):
        return user.is_authenticated and user.pk == self.captain_id

    def is_leader(self, user):
        """Captain or vice captain."""
        if not user.is_authenticated:
            return False
        if user.pk == self.captain_id:
            return True
        return self.memberships.filter(player=user, role=Membership.Role.VICE).exists()

    def can_view(self, user):
        if self.is_public:
            return True
        return user.is_authenticated and (user.is_staff or self.is_member(user))

    @property
    def is_full(self):
        return self.memberships.count() >= self.max_members


class Membership(models.Model):
    class Role(models.TextChoices):
        CAPTAIN = "captain", "القائد"
        VICE = "vice", "نائب القائد"
        PLAYER = "player", "لاعب"

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="memberships")
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="team_memberships")
    role = models.CharField("الدور", max_length=8, choices=Role.choices, default=Role.PLAYER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "عضوية فريق"
        verbose_name_plural = "عضويات الفرق"
        ordering = ["joined_at"]
        constraints = [
            models.UniqueConstraint(fields=["team", "player"], name="one_membership_per_team"),
            models.UniqueConstraint(fields=["team"], condition=Q(role="captain"), name="one_captain_membership_per_team"),
        ]

    def __str__(self):
        return f"{self.player} في {self.team}"

    @property
    def is_leader(self):
        return self.role in (self.Role.CAPTAIN, self.Role.VICE)


class Invite(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "بانتظار الرد"
        ACCEPTED = "accepted", "مقبولة"
        DECLINED = "declined", "مرفوضة"
        CANCELLED = "cancelled", "ملغية"

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="invites")
    invited = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="team_invites")
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "دعوة فريق"
        verbose_name_plural = "دعوات الفرق"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["team", "invited"], condition=Q(status="pending"), name="one_pending_invite"),
        ]

    def __str__(self):
        return f"دعوة {self.invited} إلى {self.team}"
