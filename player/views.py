from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.models import User
from notifications import routing
from teams.models import Invite
from wallet.services import panel as wallet_panel

from . import achievements, journey, stats
from . import privacy as passport_privacy
from .forms import NotificationPrefsForm, PassportPrivacyForm
from .models import Achievement


def _not_owner(view, scouts=False):
    """The player area is for every account except stadium owners and scouts, who have their own dashboards.
    ``scouts=True`` opens a page to scouts too (notifications and account settings are shared)."""
    def wrapper(request, *args, **kwargs):
        if request.user.is_stadium_owner:
            return redirect("owner:overview")
        if request.user.is_scout and not scouts:
            return redirect("scouting:dashboard")
        return view(request, *args, **kwargs)

    wrapper.__name__ = view.__name__
    wrapper.__doc__ = view.__doc__
    return login_required(wrapper)


def _shared(view):
    return _not_owner(view, scouts=True)


@_not_owner
@journey.cached_page
def home(request):
    user = request.user
    if user.is_organizer:
        from tournaments.organizer import dashboard

        return render(request, "organizer/home.html", {"section": "home", **dashboard(user)})
    if user.is_provider:
        from market.views import dashboard_context

        return render(request, "provider/home.html", {"section": "home", **dashboard_context(user)})
    achievements.sync_safely([user])
    data = journey.overview(user)
    coming = stats.upcoming(user, limit=6)
    next_up = next((row for row in coming if row["kind"] == "booking" or row["entry"].is_joined), None)
    return render(request, "player/home.html", {
        "section": "home",
        "stats": data["numbers"],
        "record": data["record"],
        "recent_games": data["games"][:3],
        "next_up": next_up,
        "coming": [row for row in coming if row is not next_up],
        "invites": Invite.objects.filter(invited=user, status=Invite.Status.PENDING).select_related("team", "invited_by"),
        "suggested": stats.suggested_matches(user),
        "new_achievements": Achievement.objects.filter(user=user)[:3],
        **dashboard_roles(user),
    })


def dashboard_roles(user, now=None):
    """Sections for what this player also does: captain or vice of a team, organizer of open matches."""
    from django.db.models import Count, Q

    from matches.models import Match, Participant
    from notifications.models import Notification
    from teams.models import Membership

    now = now or timezone.now()
    led = list(Membership.objects.filter(player=user, role__in=[Membership.Role.CAPTAIN, Membership.Role.VICE])
               .select_related("team").annotate(members=Count("team__memberships", distinct=True)))
    for m in led:
        m.pending_invites = Invite.objects.filter(team=m.team, status=Invite.Status.PENDING).count()
    organizing = list(
        Match.objects.filter(organizer=user, status=Match.Status.OPEN, end__gt=now).select_related("stadium")
        .annotate(joined=Count("participants", filter=Q(participants__status=Participant.Status.JOINED)),
                  waiting=Count("participants", filter=Q(participants__status=Participant.Status.WAITING)))
        .order_by("start")[:4]
    )
    return {
        "led_teams": led,
        "organizing": organizing,
        "recent_notes": Notification.objects.filter(user=user).order_by("-created_at")[:4],
        "upcoming_bookings": journey.bookings_upcoming(user),
    }


@_shared
def settings_view(request):
    profile = request.user.profile
    prefs = NotificationPrefsForm(instance=profile, role=request.user.role)
    has_passport = not request.user.is_scout and not request.user.has_own_desk
    minor = has_passport and passport_privacy.is_minor(request.user)
    privacy_form = PassportPrivacyForm(instance=profile, minor=minor) if has_passport else None
    password = PasswordChangeForm(request.user)
    if request.method == "POST":
        if "save_privacy" in request.POST and has_passport:
            privacy_form = PassportPrivacyForm(request.POST, instance=profile, minor=minor)
            if privacy_form.is_valid():
                privacy_form.save()
                messages.success(request, "تمام، انحفظت خصوصية جوازك.")
                return redirect("player:settings")
        elif "save_prefs" in request.POST:
            prefs = NotificationPrefsForm(request.POST, instance=profile, role=request.user.role)
            if prefs.is_valid():
                prefs.save()
                messages.success(request, "تمام، انحفظت إعدادات الإشعارات.")
                return redirect("player:settings")
        elif "change_password" in request.POST:
            password = PasswordChangeForm(request.user, request.POST)
            if password.is_valid():
                password.save()
                update_session_auth_hash(request, password.user)
                routing.password_changed(password.user)
                messages.success(request, "تغيّرت كلمة السر.")
                return redirect("player:settings")
    for name, label in (("old_password", "كلمة السر الحالية"), ("new_password1", "كلمة السر الجديدة"), ("new_password2", "أكّد كلمة السر الجديدة")):
        password.fields[name].label = label
        password.fields[name].help_text = ""
    password.error_messages["password_incorrect"] = "كلمة السر الحالية غلط."
    password.error_messages["password_mismatch"] = "كلمتين السر الجديدة مو نفس بعض."
    return render(request, "player/settings.html", {
        "section": "settings", "prefs": prefs, "password": password, "privacy_form": privacy_form,
        "outside_channels": settings.NOTIFY_BY_EMAIL or settings.NOTIFY_BY_SMS,
    })


@_not_owner
def my_passport(request):
    if request.user.has_own_desk:
        return redirect("accounts:profile")  # organizers and providers have no player passport
    return redirect("passport", username=request.user.username)


@journey.cached_page
def passport(request, username):
    person = get_object_or_404(User.objects.select_related("profile"), username=username, is_active=True)
    if person.is_scout:
        raise Http404("الكشافين ما عندهم جواز لاعب.")
    if person.is_stadium_owner or person.has_own_desk:
        return redirect("accounts:public_profile", username=username)
    access = passport_privacy.access(person, request.user)
    if not access.allowed:
        status = 403 if request.user.is_authenticated or access.reason != "login" else 200
        return render(request, "player/passport_closed.html", {"person": person, "reason": access.reason}, status=status)
    if access.is_me:
        achievements.sync_safely([person])
    data = journey.overview(person)
    earned = list(Achievement.objects.filter(user=person)) if access.achievements else []
    games = data["games"] if access.history else []
    current, past = journey.team_history(person) if access.teams else ([], [])
    card = None
    if access.is_me or access.stats:
        from wallet.data import membership
        from wallet.models import WalletPass

        card = membership(person) if access.is_me else WalletPass.objects.filter(user=person).first()
    from wallet import designs

    design = designs.resolve(card.design if card else designs.DEFAULT)
    return render(request, "player/passport.html", {
        "design": design,
        "section": "passport" if access.is_me else "",
        "person": person,
        "access": access,
        "stats": data["numbers"],
        "record": data["record"],
        "focus": journey.focus(person.profile, data["numbers"], data["record"]) if access.stats else [],
        "achievements": achievements.listing(person, earned) if access.achievements else [],
        "earned_count": len(earned),
        "history": games[:8],
        "timeline": journey.timeline(person, data["games"], earned) if access.history else [],
        "by_tournament": journey.by_tournament(data["games"], person) if access.stats else [],
        "rating_trend": journey.rating_trend(person) if access.stats else [],
        "current_teams": current,
        "past_teams": past,
        "membership": card,
        "is_me": access.is_me,
        "share_url": request.build_absolute_uri(),
        "wallet": wallet_panel(person) if access.is_me else None,
    })


TABS = {"upcoming": "الجاية", "completed": "اللي انتهت", "cancelled": "الملغية"}


@_not_owner
def my_matches(request):
    """Every match and tournament game of the player, in three tabs, paginated."""
    if request.user.has_own_desk:
        return redirect("player:home")
    tab = request.GET.get("show") if request.GET.get("show") in TABS else "upcoming"
    if tab == "upcoming":
        rows = journey.upcoming_rows(request.user)
    elif tab == "completed":
        rows = journey.completed_games(request.user)
    else:
        rows = journey.cancelled_rows(request.user)
    page = Paginator(rows, 12).get_page(request.GET.get("page"))
    return render(request, "player/matches.html", {"section": "my_matches", "show": tab, "tabs": TABS, "page": page})
