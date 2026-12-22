"""Scout pages (/scouting/…) and the player's side (/me/scouts/…). Every access check runs on the server."""
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.models import User

from . import policy, selectors, services
from .forms import (
    PRIVACY_FIELDS, ContactForm, DiscoverForm, EntryForm, NoteForm, PrivacyForm, ScoutProfileForm, TrialForm,
)
from .models import ActivityAlert, ScoutAuditLog, ScoutBlock, ScoutingNote, ScoutRequest, Watchlist, WatchEntry
from .services import ScoutError


def scout_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_scout:
            raise PermissionDenied("هالصفحة لحسابات الكشافين.")
        profile = policy.scout_profile(request.user)
        if profile is None:  # a scout account that hasn't set up (or switched off) its profile
            if request.method == "POST":
                raise PermissionDenied("كمّل ملفك ككشّاف أول.")
            return redirect("scouting:join")
        request.scout = profile
        return view(request, *args, **kwargs)
    return wrapper


def _throttled(request):
    if services.throttle(request.user, "views", settings.SCOUT_VIEWS_PER_HOUR, 3600):
        services.audit(request.user, ScoutAuditLog.Action.DENIED, detail="view rate limit")
        return render(request, "scouting/slow_down.html", {"section": "scouting"}, status=429)
    return None


def _visible_player(request, username):
    player = User.objects.select_related("profile").filter(username=username).first()
    if player is None or not policy.can_view(request.user, player):
        services.audit(request.user, ScoutAuditLog.Action.DENIED, player, "player page")
        raise Http404("اللاعب مو متاح للكشافين.")
    return player


def _ctx(request, **extra):
    return {"section": "scouting", "scout": getattr(request, "scout", None), **extra}


# ---- Scout role ----

@login_required
def join(request):
    if policy.is_scout(request.user):
        return redirect("scouting:dashboard")
    if not policy.can_become_scout(request.user):
        raise PermissionDenied("الكشافين لهم حساب خاص. سجّل حساب جديد واختر «كشّاف مواهب».")
    form = ScoutProfileForm(request.POST or None, initial={"display_name": request.user.get_full_name()})
    if request.method == "POST" and form.is_valid():
        services.activate(request.user, **form.cleaned_data)
        messages.success(request, "تفعّل ملفك ككشّاف.")
        return redirect("scouting:dashboard")
    return render(request, "scouting/join.html", _ctx(request, form=form))


@scout_required
def dashboard(request):
    user = request.user
    entries = WatchEntry.objects.filter(watchlist__scout=user)
    watched = User.objects.filter(pk__in=entries.values("player_id")).select_related("profile")
    upcoming = []
    watched = list(watched[:30])
    # One query for who this scout may still see, instead of a profile and a visibility query per player.
    visible = set(policy.visible_players(user).filter(pk__in=[p.pk for p in watched]).values_list("pk", flat=True))
    for player in watched:
        if player.pk in visible:
            for row in selectors.activities(player, limit=3):
                upcoming.append({**row, "player": player})
    upcoming.sort(key=lambda r: r["start"])
    week_ago = timezone.now() - timedelta(days=7)
    services.expire_old()
    numbers = {
        "players": entries.values("player").distinct().count(),
        "lists": Watchlist.objects.filter(scout=user).count(),
        "alerts": ActivityAlert.objects.filter(scout=user, created_at__gte=week_ago).count(),
        "upcoming": len(upcoming),
        "contact_pending": ScoutRequest.objects.filter(scout=user, kind="contact", status="pending").count(),
        "trial_pending": ScoutRequest.objects.filter(scout=user, kind="trial", status="pending").count(),
    }
    return render(request, "scouting/dashboard.html", _ctx(
        request, numbers=numbers, upcoming=upcoming[:6],
        alerts=ActivityAlert.objects.filter(scout=user).select_related("player")[:5],
    ))


@scout_required
def profile(request):
    form = ScoutProfileForm(request.POST or None, instance=request.scout)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "انحفظ ملفك.")
        return redirect("scouting:profile")
    return render(request, "scouting/profile.html", _ctx(request, form=form))


# ---- Discovery ----

@scout_required
def discover(request):
    slow = _throttled(request)
    if slow:
        return slow
    form = DiscoverForm(request.GET or None)
    filters = {k: v for k, v in form.cleaned_data.items() if v not in (None, "", False)} if form.is_valid() else {}
    page = Paginator(selectors.discover(request.user, **filters), 12).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "scouting/discover.html", _ctx(
        request, form=form, page=page, query=query.urlencode(), filtered=bool(filters),
        lists=Watchlist.objects.filter(scout=request.user),
    ))


@scout_required
def player_page(request, username):
    slow = _throttled(request)
    if slow:
        return slow
    player = _visible_player(request, username)
    data = selectors.card(request.user, player)
    return render(request, "scouting/player.html", _ctx(
        request, **data,
        lists=Watchlist.objects.filter(scout=request.user),
        in_lists=WatchEntry.objects.filter(watchlist__scout=request.user, player=player).select_related("watchlist"),
        notes=ScoutingNote.objects.filter(scout=request.user, player=player),
        note_form=NoteForm(),
        pending=ScoutRequest.objects.filter(scout=request.user, player=player, status="pending").values_list("kind", flat=True),
    ))


@scout_required
@require_POST
def watch(request, username):
    player = _visible_player(request, username)
    watchlist = get_object_or_404(Watchlist, pk=request.POST.get("watchlist"), scout=request.user)
    try:
        services.add_player(request.user, watchlist, player, request.POST.get("priority") or "medium")
        messages.success(request, f"انضاف لقائمة «{watchlist.name}».")
    except ScoutError as error:
        messages.error(request, str(error))
    back = request.POST.get("next", "")
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        return redirect(back)
    return redirect("scouting:player", username=username)


@scout_required
@require_POST
def add_note(request, username):
    player = _visible_player(request, username)
    form = NoteForm(request.POST)
    if form.is_valid():
        note = form.save(commit=False)
        note.scout, note.player = request.user, player
        note.save()
        messages.success(request, "انحفظت الملاحظة. محد يشوفها غيرك.")
    else:
        messages.error(request, "اكتب عنوان للملاحظة.")
    return redirect("scouting:player", username=username)


def _own_note(request, pk):
    return get_object_or_404(ScoutingNote.objects.select_related("player"), pk=pk, scout=request.user)


@scout_required
def edit_note(request, pk):
    note = _own_note(request, pk)
    form = NoteForm(request.POST or None, instance=note)
    if request.method == "POST":
        if "delete" in request.POST:
            note.delete()
            messages.success(request, "انحذفت الملاحظة.")
            return redirect("scouting:notes")
        if form.is_valid():
            form.save()
            messages.success(request, "انحفظت الملاحظة.")
            return redirect("scouting:notes")
    return render(request, "scouting/note_edit.html", _ctx(request, form=form, note=note))


@scout_required
def notes(request):
    items = ScoutingNote.objects.filter(scout=request.user).select_related("player")
    q = request.GET.get("q", "").strip()
    if q:
        items = items.filter(Q(title__icontains=q) | Q(player__first_name__icontains=q) | Q(player__last_name__icontains=q))
    page = Paginator(items, 15).get_page(request.GET.get("page"))
    return render(request, "scouting/notes.html", _ctx(request, page=page, q=q))


# ---- Watchlists ----

@scout_required
def lists(request):
    if request.method == "POST":
        try:
            wl = services.create_list(request.user, request.POST.get("name", ""), request.POST.get("description", ""))
            return redirect("scouting:list", pk=wl.pk)
        except ScoutError as error:
            messages.error(request, str(error))
    items = Watchlist.objects.filter(scout=request.user).annotate(players=Count("entries"))
    return render(request, "scouting/lists.html", _ctx(request, items=items))


SORT_ENTRIES = {"added": "-added_at", "name": "player__first_name", "priority": "priority_rank"}


@scout_required
def watchlist(request, pk):
    wl = get_object_or_404(Watchlist, pk=pk, scout=request.user)
    if request.method == "POST":
        try:
            if "delete" in request.POST:
                services.delete_list(request.user, wl)
                messages.success(request, "انحذفت القائمة.")
                return redirect("scouting:lists")
            services.rename_list(request.user, wl, request.POST.get("name", ""), request.POST.get("description"))
            messages.success(request, "انحفظت القائمة.")
        except ScoutError as error:
            messages.error(request, str(error))
        return redirect("scouting:list", pk=wl.pk)
    entries = wl.entries.select_related("player__profile").annotate(priority_rank=Case(
        When(priority="high", then=Value(0)), When(priority="medium", then=Value(1)), default=Value(2),
        output_field=IntegerField()))
    q = request.GET.get("q", "").strip()
    if q:
        entries = entries.filter(Q(player__first_name__icontains=q) | Q(player__last_name__icontains=q) | Q(notes__icontains=q))
    sort = request.GET.get("sort", "added")
    entries = entries.order_by(SORT_ENTRIES.get(sort, "-added_at"), "pk")
    rows = [{"entry": e, "visible": policy.can_view(request.user, e.player), "form": EntryForm(instance=e, prefix=f"e{e.pk}")}
            for e in entries]
    return render(request, "scouting/watchlist.html", _ctx(
        request, wl=wl, rows=rows, q=q, sort=sort, other_lists=Watchlist.objects.filter(scout=request.user).exclude(pk=wl.pk),
    ))


@scout_required
@require_POST
def entry_action(request, pk):
    entry = get_object_or_404(WatchEntry.objects.select_related("watchlist", "player"), pk=pk, watchlist__scout=request.user)
    back = entry.watchlist_id
    action = request.POST.get("action")
    try:
        if action == "remove":
            services.remove_entry(request.user, entry)
            messages.success(request, "انشال اللاعب من القائمة.")
        elif action == "move":
            target = get_object_or_404(Watchlist, pk=request.POST.get("to"), scout=request.user)
            services.move_entry(request.user, entry, target)
            messages.success(request, f"انتقل لقائمة «{target.name}».")
        else:
            form = EntryForm(request.POST, instance=entry, prefix=f"e{entry.pk}")
            if form.is_valid():
                services.update_entry(request.user, entry, priority=form.cleaned_data["priority"],
                                      notes=form.cleaned_data["notes"], notify_on=form.cleaned_data["notify"])
                messages.success(request, "انحفظ.")
    except ScoutError as error:
        messages.error(request, str(error))
    return redirect("scouting:list", pk=back)


@scout_required
def compare(request):
    watched = User.objects.filter(
        pk__in=WatchEntry.objects.filter(watchlist__scout=request.user).values("player_id")).select_related("profile")
    picked = request.GET.getlist("p")[:4]
    chosen = sorted(watched.filter(username__in=picked), key=lambda u: picked.index(u.username))
    rows = selectors.compare(request.user, chosen)
    return render(request, "scouting/compare.html", _ctx(
        request, watched=watched.order_by("first_name"), chosen={u.username for u in chosen},
        rows=rows, board=selectors.compare_board(rows) if len(rows) > 1 else None,
    ))


@scout_required
def alerts_page(request):
    items = ActivityAlert.objects.filter(scout=request.user).select_related("player")
    page = Paginator(items, 20).get_page(request.GET.get("page"))
    return render(request, "scouting/alerts.html", _ctx(request, page=page))


# ---- Contact requests and trial invitations ----

@scout_required
def contact(request, username):
    player = _visible_player(request, username)
    kind = ScoutRequest.Kind.TRIAL if request.GET.get("kind") == "trial" or request.POST.get("kind") == "trial" else ScoutRequest.Kind.CONTACT
    what = "trial" if kind == ScoutRequest.Kind.TRIAL else "contact"
    if not policy.allowed(request.user, player, what):
        messages.error(request, "اللاعب ما يستقبل هالنوع من الطلبات.")
        return redirect("scouting:player", username=username)
    Form = TrialForm if kind == ScoutRequest.Kind.TRIAL else ContactForm
    form = Form(request.POST or None, initial={"organization": request.scout.organization})
    if request.method == "POST" and form.is_valid():
        try:
            services.send_request(request.user, player, kind, **form.cleaned_data)
            messages.success(request, "وصل طلبك للاعب. بيوصلك إشعار لما يرد.")
            return redirect("scouting:requests")
        except ScoutError as error:
            messages.error(request, str(error))
    return render(request, "scouting/contact.html", _ctx(request, form=form, player=player, kind=kind))


@scout_required
def sent_requests(request):
    if request.method == "POST":
        item = get_object_or_404(ScoutRequest, pk=request.POST.get("request"), scout=request.user)
        try:
            services.cancel_request(request.user, item)
            messages.success(request, "انلغى الطلب.")
        except ScoutError as error:
            messages.error(request, str(error))
        return redirect("scouting:requests")
    services.expire_old()
    items = ScoutRequest.objects.filter(scout=request.user).select_related("player")
    page = Paginator(items, 20).get_page(request.GET.get("page"))
    return render(request, "scouting/requests.html", _ctx(request, page=page))


# ---- The player's side ----

def _player_only(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if request.user.is_stadium_owner:
            return redirect("owner:overview")
        if request.user.is_scout:
            return redirect("scouting:dashboard")
        return view(request, *args, **kwargs)
    return wrapper


@_player_only
def privacy(request):
    current = policy.privacy(request.user)
    form = PrivacyForm(request.POST or None, instance=current)
    if request.method == "POST" and form.is_valid():
        try:
            services.save_privacy(request.user, {f: form.cleaned_data[f] for f in PRIVACY_FIELDS})
            messages.success(request, "انحفظت إعدادات الخصوصية، وتطبّقت من الحين.")
            return redirect("scouts_me:privacy")
        except ScoutError as error:
            messages.error(request, str(error))
    return render(request, "scouting/privacy.html", {
        "section": "scouts_me", "form": form, "adult": policy.is_adult(request.user),
        "has_dob": bool(request.user.profile.date_of_birth),
    })


@_player_only
def inbox(request):
    services.expire_old()
    items = ScoutRequest.objects.filter(player=request.user).select_related("scout__scout_profile")
    page = Paginator(items, 15).get_page(request.GET.get("page"))
    blocked = ScoutBlock.objects.filter(player=request.user).select_related("scout__scout_profile")
    return render(request, "scouting/inbox.html", {"section": "scouts_me", "page": page, "blocked": blocked,
                                                   "privacy": policy.privacy(request.user)})


@_player_only
@require_POST
def answer(request, pk):
    item = ScoutRequest.objects.filter(pk=pk, player=request.user).select_related("scout").first()
    if item is None:
        services.audit(request.user, ScoutAuditLog.Action.DENIED, detail=f"answer {pk}")
        raise Http404
    action = request.POST.get("action")
    try:
        if action in ("accept", "decline"):
            services.respond(request.user, item, action == "accept")
            messages.success(request, "وصل ردّك للكشّاف.")
        elif action == "block":
            services.block(request.user, item.scout)
            messages.success(request, "حظرنا الكشّاف. ما يقدر يشوفك ولا يتواصل معك.")
        elif action == "report":
            services.report(request.user, item, request.POST.get("reason", ""))
            messages.success(request, "وصل بلاغك لإدارة تقسيمة، وحظرنا الكشّاف.")
    except ScoutError as error:
        messages.error(request, str(error))
    return redirect("scouts_me:inbox")


@_player_only
@require_POST
def unblock(request, pk):
    block = get_object_or_404(ScoutBlock, pk=pk, player=request.user)
    services.unblock(request.user, block.scout)
    messages.success(request, "فكّينا الحظر.")
    return redirect("scouts_me:inbox")
