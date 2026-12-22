"""A tournament's match crew: the referees, commentators and photographers the organizer brings in.

Built on the crew hiring flow in the professionals app: the organizer sends a request tied to the tournament,
the crew member accepts or declines, and after the work the organizer rates it. Nobody joins a crew without
accepting, and only the tournament's organizer can send these requests or rate them.
"""
from datetime import datetime, time, timedelta

from django.db.models import Avg, Count, F, Q
from django.utils import timezone

from professionals import services as pro_services
from professionals.models import Kind, ProfessionalProfile, ProRequest, ServiceType

from .services import TournamentError

# What each kind does for a whole tournament.
SERVICES = {
    Kind.REFEREE: [ServiceType.REFEREE_MAIN, ServiceType.REFEREE_ASSISTANT, ServiceType.REFEREE_FOURTH],
    Kind.COMMENTATOR: [ServiceType.COMMENTARY_TOURNAMENT],
    Kind.PHOTOGRAPHER: [ServiceType.PHOTO_TOURNAMENT],
}
LIVE = (ProRequest.Status.PENDING, ProRequest.Status.ACCEPTED, ProRequest.Status.COMPLETED)


def requests_for(tournament):
    return (ProRequest.objects.filter(tournament=tournament)
            .select_related("profile__user__profile", "review").order_by("profile__kind", "-created_at"))


def crew(tournament):
    """Accepted and finished crew members, grouped by kind, for anyone to see."""
    grouped = {value: [] for value in Kind.values}
    for item in requests_for(tournament).filter(status__in=(ProRequest.Status.ACCEPTED, ProRequest.Status.COMPLETED)):
        grouped[item.profile.kind].append(item)
    return [(value, label, grouped[value]) for value, label in Kind.choices if grouped[value]]


def candidates(tournament, kind, *, city="", query=""):
    """Published crew of one kind, best rated first. The tournament's city by default."""
    if kind not in Kind.values:
        kind = Kind.REFEREE
    city = city or tournament.city
    taken = ProRequest.objects.filter(tournament=tournament, status__in=LIVE).values("profile_id")
    qs = (ProfessionalProfile.objects.published().filter(kind=kind).exclude(user=tournament.organizer).exclude(pk__in=taken)
          .annotate(score=Avg("reviews__rating", filter=Q(reviews__is_hidden=False)),
                    reviews_count=Count("reviews", filter=Q(reviews__is_hidden=False), distinct=True))
          .select_related("user"))
    if city:
        qs = qs.filter(Q(city=city) | Q(service_cities__icontains=city))
    if query:
        qs = qs.filter(Q(display_name__icontains=query) | Q(user__username__icontains=query))
    return qs.order_by(F("score").desc(nulls_last=True), "-reviews_count", "display_name")


def default_start(tournament):
    """The first day of the tournament at 4 pm, or the next full hour if that has passed."""
    start = timezone.make_aware(datetime.combine(tournament.starts_on, time(16)))
    now = timezone.localtime()
    return start if start > now else now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


def invite(tournament, *, by, profile, service_type, starts_at, note="", agreed_price=None, contact=""):
    if tournament.organizer_id != by.pk:
        raise TournamentError("طاقم البطولة يضيفه منظمها بس.")
    if tournament.status in (tournament.Status.FINISHED, tournament.Status.CANCELLED):
        raise TournamentError("البطولة خلصت أو انلغت، ما تقدر تضيف طاقم.")
    if service_type not in SERVICES.get(profile.kind, ()):
        raise TournamentError("المهمة ما تناسب هالشخص.")
    if ProRequest.objects.filter(tournament=tournament, profile=profile, status__in=LIVE).exists():
        raise TournamentError(f"{profile.display_name} موجود في طاقم البطولة أو عنده طلب منك.")
    label = dict(ServiceType.choices)[service_type]
    description = note.strip() or f"{label} في {tournament.name}."
    try:
        return pro_services.create_request(
            by, profile, service_type=service_type, starts_at=starts_at, description=description,
            venue=str(tournament.stadium or tournament.city), tournament=tournament,
            agreed_price=agreed_price, requester_contact=contact,
        )
    except pro_services.ProError as error:
        raise TournamentError(str(error)) from error


def summary(tournament):
    counts = dict(ProRequest.objects.filter(tournament=tournament).values_list("status").annotate(n=Count("pk")))
    return {
        "confirmed": counts.get(ProRequest.Status.ACCEPTED, 0) + counts.get(ProRequest.Status.COMPLETED, 0),
        "pending": counts.get(ProRequest.Status.PENDING, 0),
        "to_rate": ProRequest.objects.filter(tournament=tournament, status=ProRequest.Status.COMPLETED, review__isnull=True).count(),
    }
