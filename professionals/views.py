from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Exists, Max, OuterRef, Q, Subquery
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import SAUDI_CITIES, User
from market.models import Service

from . import licensing, policy, services
from .forms import AlbumForm, HireForm, ItemForm, ProfileForm, QualificationForm, UploadForm, WorkForm
from .models import (
    KIND_ICONS, Album, Assessment, BadgeAward, BadgeDefinition, Kind, PortfolioItem, ProfessionalProfile, ProRequest,
    ProReview, Qualification, Recording, RefereeAttempt, Specialty, WorkEntry,
)

PAGE = 18


def _kind_or_404(kind):
    if kind not in Kind.values:
        raise Http404
    return kind


def _back(request, fallback):
    """A same-site ``next`` from the form (e.g. the tournament crew page), else ``fallback``."""
    from django.utils.http import url_has_allowed_host_and_scheme

    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return target
    return fallback


def _mine(request, kind):
    return get_object_or_404(ProfessionalProfile, user=request.user, kind=_kind_or_404(kind))


# ---------------------------------------------------------------- discovery

def discover(request):
    kind = request.GET.get("kind", "")
    kind = kind if kind in Kind.values else ""
    city = request.GET.get("city", "")
    specialty = request.GET.get("specialty", "")
    availability = request.GET.get("availability", "")
    q = request.GET.get("q", "").strip()[:60]
    language = request.GET.get("language", "")
    badge = request.GET.get("badge", "")
    min_rating = request.GET.get("rating", "")
    min_score = request.GET.get("score", "")
    with_portfolio = request.GET.get("portfolio") == "1"
    verified_only = request.GET.get("verified") == "1"

    profiles = ProfessionalProfile.objects.published().select_related("user", "user__profile").prefetch_related("specialties")
    if kind:
        profiles = profiles.filter(kind=kind)
    if city:
        profiles = profiles.filter(Q(city=city) | Q(service_cities__icontains=city))
    if specialty:
        profiles = profiles.filter(specialties__slug=specialty)
    if availability:
        profiles = profiles.filter(availability=availability)
    if q:
        profiles = profiles.filter(Q(display_name__icontains=q) | Q(bio__icontains=q) | Q(competitions__icontains=q))
    if kind == Kind.COMMENTATOR and language:
        profiles = profiles.filter(languages__icontains=language)
    if kind in (Kind.COMMENTATOR, Kind.REFEREE) and badge:
        profiles = profiles.filter(user__badge_awards__badge__slug=badge, user__badge_awards__status=BadgeAward.Status.ACTIVE,
                                   user__badge_awards__is_public=True)
    if kind == Kind.PHOTOGRAPHER and with_portfolio:
        profiles = profiles.filter(Exists(PortfolioItem.objects.filter(profile=OuterRef("pk"), is_public=True, is_archived=False,
                                                                       is_hidden_by_staff=False)))
    if kind == Kind.REFEREE and verified_only:
        profiles = profiles.filter(Exists(Qualification.objects.filter(profile=OuterRef("pk"), status=Qualification.Status.VERIFIED)))

    reviews = ProReview.objects.filter(profile=OuterRef("pk"), is_hidden=False).values("profile")
    profiles = profiles.annotate(
        avg_rating=Subquery(reviews.annotate(a=Avg("rating")).values("a")[:1]),
        reviews_count=Subquery(reviews.annotate(c=Count("pk")).values("c")[:1]),
        best_commentary=Subquery(Assessment.objects.filter(recording__user=OuterRef("user"), status=Assessment.Status.COMPLETED)
                                 .values("recording__user").annotate(m=Max("overall")).values("m")[:1]),
        best_referee=Subquery(RefereeAttempt.objects.filter(user=OuterRef("user"), status=RefereeAttempt.Status.COMPLETED)
                              .values("user").annotate(m=Max("score")).values("m")[:1]),
    )
    if min_rating.isdigit():
        profiles = profiles.filter(avg_rating__gte=int(min_rating))
    if min_score.isdigit() and kind == Kind.COMMENTATOR:
        profiles = profiles.filter(best_commentary__gte=int(min_score), show_assessments=True)
    if min_score.isdigit() and kind == Kind.REFEREE:
        profiles = profiles.filter(best_referee__gte=int(min_score), show_assessments=True)

    profiles = profiles.distinct().order_by("-verification", "-updated_at")
    page = Paginator(profiles, PAGE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "professionals/discover.html", {
        "section": "pros", "page": page, "query": params.urlencode(), "kind": kind, "kinds": Kind.choices, "icons": KIND_ICONS,
        "cities": SAUDI_CITIES, "city": city, "q": q, "availability": availability,
        "availabilities": ProfessionalProfile.Availability.choices, "specialty": specialty, "language": language, "badge": badge,
        "rating": min_rating, "score": min_score, "portfolio": with_portfolio, "verified": verified_only,
        "specialties": Specialty.objects.filter(is_active=True, group__in=_groups(kind)) if kind else [],
        "languages": ProfessionalProfile.LANGUAGES,
        "badges": BadgeDefinition.objects.filter(is_active=True, kind=kind) if kind in (Kind.COMMENTATOR, Kind.REFEREE) else [],
    })


def _groups(kind):
    from .forms import GROUPS

    return GROUPS.get(kind, [])


# ---------------------------------------------------------------- public profile

def profile(request, kind, username):
    _kind_or_404(kind)
    person = get_object_or_404(User, username=username)
    pro = get_object_or_404(ProfessionalProfile.objects.select_related("user__profile"), user=person, kind=kind)
    if not policy.can_see_profile(request.user, pro):
        raise Http404
    is_owner = request.user.is_authenticated and request.user.pk == person.pk
    avg, count = services.rating(pro)
    context = {
        "section": "pros", "pro": pro, "is_owner": is_owner, "is_public": policy.is_public(pro), "rating": avg,
        "reviews_count": count, "reviews": pro.reviews.filter(is_hidden=False).select_related("reviewer", "request")[:10],
        "jobs_done": services.completed_jobs(pro), "work": pro.work.all(),
        "qualifications": pro.qualifications.filter(status=Qualification.Status.VERIFIED),
        "badges": BadgeAward.objects.filter(user=person, badge__kind=kind, status=BadgeAward.Status.ACTIVE, is_public=True).select_related("badge", "law_version"),
        "market_services": Service.objects.active().filter(provider=person, category=kind)[:6],
        "can_hire": policy.can_hire(request.user, pro),
        "jobs": pro.requests.filter(status=ProRequest.Status.COMPLETED).select_related("match", "tournament")[:8],
    }
    if kind == Kind.PHOTOGRAPHER:
        items = pro.items.filter(is_archived=False, is_hidden_by_staff=False).select_related("album", "category")
        if not is_owner:
            items = items.filter(is_public=True).filter(Q(album__isnull=True) | Q(album__is_public=True, album__is_archived=False))
        items = list(items[:60])
        for item in items:
            item.verified = services.verified_event(item)
        context["items"] = items
        context["albums"] = pro.albums.filter(is_archived=False, **({} if is_owner else {"is_public": True})).select_related("cover")
    elif kind == Kind.COMMENTATOR:
        recordings = Recording.objects.filter(user=person).select_related("test", "assessment")
        if not is_owner:
            recordings = recordings.filter(is_published=True)
        context["recordings"] = recordings[:30]
        context["show_results"] = pro.show_assessments or is_owner
    else:
        attempts = RefereeAttempt.objects.filter(user=person, status=RefereeAttempt.Status.COMPLETED).select_related("test", "law_version")
        if not is_owner:
            attempts = attempts.filter(is_public=True) if pro.show_assessments else attempts.none()
        context["attempts"] = attempts[:20]
    return render(request, "professionals/profile.html", context)


def album(request, kind, username, pk):
    _kind_or_404(kind)
    item = get_object_or_404(Album.objects.select_related("profile__user"), pk=pk, profile__user__username=username, profile__kind=kind)
    owner = request.user.is_authenticated and request.user.pk == item.profile.user_id
    if not owner and (item.is_archived or not item.is_public or not policy.is_public(item.profile)):
        raise Http404
    photos = item.items.filter(is_archived=False, is_hidden_by_staff=False)
    if not owner:
        photos = photos.filter(is_public=True)
    photos = list(photos)
    for photo in photos:
        photo.verified = services.verified_event(photo)
    return render(request, "professionals/album.html", {"section": "pros", "album": item, "pro": item.profile, "photos": photos})


# ---------------------------------------------------------------- my professional side

@login_required
def dashboard(request):
    if not policy.can_have_profile(request.user):
        messages.info(request, "ملفات طاقم المباريات للاعبين ومقدمي الخدمات. حساب المنظم يدعو الطاقم لبطولاته.")
        return redirect(request.user.home_url)
    mine = {p.kind: p for p in request.user.pro_profiles.all()}
    return render(request, "professionals/dashboard.html", {
        "section": "pro_me", "cards": [(value, label, KIND_ICONS[value], mine.get(value)) for value, label in Kind.choices],
        "received": ProRequest.objects.filter(profile__user=request.user, status=ProRequest.Status.PENDING).count(),
        "badges": BadgeAward.objects.filter(user=request.user, status=BadgeAward.Status.ACTIVE).count(),
        "recordings": Recording.objects.filter(user=request.user).count(),
        "attempts": RefereeAttempt.objects.filter(user=request.user).count(),
        "can_publish": policy.can_publish(request.user),
        "licenses": licensing.for_user(request.user),
    })


@login_required
def edit(request, kind):
    _kind_or_404(kind)
    if not policy.can_have_profile(request.user):
        raise PermissionDenied
    pro = ProfessionalProfile.objects.filter(user=request.user, kind=kind).first()
    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=pro, kind=kind)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.user, obj.kind = request.user, kind
            try:
                services.save_profile(obj, request.user)
                form.save_m2m()
                messages.success(request, "انحفظ ملفك ✅")
            except services.ProError as error:
                if obj.pk:
                    form.save_m2m()
                messages.warning(request, str(error))
            if obj.pk and kind == Kind.REFEREE:
                for issued in licensing.sync(obj):
                    messages.success(request, f"صدرت شهادتك في {issued.test.role or issued.test} من اختبار اجتزته قبل 🏅")
                field = form.cleaned_data.get("license_test")
                if field is not None:
                    try:
                        license = licensing.apply(obj, field)
                    except licensing.LicenseError as error:
                        messages.warning(request, str(error))
                    else:
                        if license.status != license.Status.APPROVED:
                            return redirect(f"{reverse('professionals:license')}#field-{license.test_id}")
            return redirect("professionals:dashboard")
    else:
        initial = {}
        if pro is None:
            profile = request.user.profile
            initial = {"display_name": request.user.get_full_name() or request.user.username, "city": profile.city, "bio": profile.bio}
        form = ProfileForm(instance=pro, kind=kind, initial=initial)
    return render(request, "professionals/edit.html", {
        "section": "pro_me", "form": form, "pro": pro, "kind": kind, "kind_label": Kind(kind).label,
        "work_form": WorkForm(), "qualification_form": QualificationForm(), "can_publish": policy.can_publish(request.user),
    })


@login_required
@require_POST
def add_work(request, kind):
    pro = _mine(request, kind)
    form = WorkForm(request.POST)
    if form.is_valid():
        entry = form.save(commit=False)
        entry.profile = pro
        entry.save()
        messages.success(request, "انضافت الخبرة.")
    else:
        messages.error(request, "تأكد من بيانات الخبرة.")
    return redirect("professionals:edit", kind)


@login_required
@require_POST
def delete_work(request, kind, pk):
    get_object_or_404(WorkEntry, pk=pk, profile=_mine(request, kind)).delete()
    return redirect("professionals:edit", kind)


@login_required
@require_POST
def add_qualification(request, kind):
    pro = _mine(request, kind)
    form = QualificationForm(request.POST, request.FILES)
    if form.is_valid():
        item = form.save(commit=False)
        item.profile = pro
        item.save()
        messages.success(request, "وصل المؤهل للإدارة، ويطلع في ملفك بعد ما يتوثق.")
    else:
        messages.error(request, " ".join(e for errors in form.errors.values() for e in errors))
    return redirect("professionals:edit", kind)


@login_required
def my_badges(request):
    awards = BadgeAward.objects.filter(user=request.user).select_related("badge", "law_version")
    if request.method == "POST":
        award = get_object_or_404(awards, pk=request.POST.get("award"))
        award.is_public = request.POST.get("public") == "1"
        award.save(update_fields=["is_public"])
        return redirect("professionals:badges")
    return render(request, "professionals/badges.html", {"section": "pro_me", "awards": awards})


# ---------------------------------------------------------------- photographer portfolio

@login_required
def portfolio(request):
    pro = _mine(request, Kind.PHOTOGRAPHER)
    upload = UploadForm(profile=pro)
    album_form = AlbumForm(user=request.user)
    if request.method == "POST" and "photos" in request.FILES:
        upload = UploadForm(request.POST, request.FILES, profile=pro)
        if upload.is_valid():
            try:
                items = services.add_photos(pro, upload.cleaned_data["photos"], album=upload.cleaned_data["album"],
                                            category=upload.cleaned_data["category"])
                messages.success(request, f"انرفعت {len(items)} صورة ✅")
                return redirect("professionals:portfolio")
            except services.ProError as error:
                messages.error(request, str(error))
    elif request.method == "POST":
        album_form = AlbumForm(request.POST, user=request.user)
        if album_form.is_valid():
            item = album_form.save(commit=False)
            item.profile = pro
            item.save()
            messages.success(request, "انضاف الألبوم.")
            return redirect("professionals:portfolio")
    show_archived = request.GET.get("archived") == "1"
    items = pro.items.filter(is_archived=show_archived).select_related("album", "category")
    return render(request, "professionals/portfolio.html", {
        "section": "pro_me", "pro": pro, "upload": upload, "album_form": album_form, "items": items,
        "albums": pro.albums.filter(is_archived=False), "show_archived": show_archived,
    })


@login_required
def album_edit(request, pk):
    pro = _mine(request, Kind.PHOTOGRAPHER)
    item = get_object_or_404(Album, pk=pk, profile=pro)
    form = AlbumForm(request.POST or None, instance=item, user=request.user)
    if request.method == "POST":
        if request.POST.get("archive"):
            item.is_archived = True
            item.save(update_fields=["is_archived"])
            messages.info(request, "انأرشف الألبوم، وصوره باقية في معرضك.")
            return redirect("professionals:portfolio")
        if form.is_valid():
            form.save()
            cover = request.POST.get("cover")
            if cover:
                item.cover = item.items.filter(pk=cover).first()
                item.save(update_fields=["cover"])
            messages.success(request, "انحفظ الألبوم.")
            return redirect("professionals:portfolio")
    return render(request, "professionals/album_edit.html", {"section": "pro_me", "form": form, "album": item, "photos": item.items.filter(is_archived=False)})


@login_required
def item_edit(request, pk):
    pro = _mine(request, Kind.PHOTOGRAPHER)
    item = get_object_or_404(PortfolioItem, pk=pk, profile=pro)
    form = ItemForm(request.POST or None, instance=item, profile=pro)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "انحفظت الصورة.")
        return redirect("professionals:portfolio")
    return render(request, "professionals/item_edit.html", {"section": "pro_me", "form": form, "item": item})


@login_required
@require_POST
def item_action(request, pk, action):
    pro = _mine(request, Kind.PHOTOGRAPHER)
    item = get_object_or_404(PortfolioItem, pk=pk, profile=pro)
    if action in ("up", "down"):
        services.move_item(item, action)
    elif action == "feature":
        services.feature_item(item)
    elif action in ("archive", "restore"):
        item.is_archived = action == "archive"
        item.save(update_fields=["is_archived"])
    elif action == "delete":
        services.delete_item(item)
        messages.info(request, "انحذفت الصورة نهائيًا.")
    else:
        raise Http404
    return redirect(_back(request, reverse("professionals:portfolio")))


# ---------------------------------------------------------------- hiring

@login_required
def hire(request, kind, username):
    pro = get_object_or_404(ProfessionalProfile, kind=_kind_or_404(kind), user__username=username)
    if not policy.can_hire(request.user, pro):
        messages.info(request, "ما تقدر ترسل طلب لهالملف.")
        return redirect(pro.get_absolute_url() if policy.is_public(pro) else "professionals:discover")
    form = HireForm(request.POST or None, profile=pro, user=request.user)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            item = services.create_request(request.user, pro, service_type=data["service_type"], starts_at=data["starts_at"],
                                           ends_at=data["ends_at"], venue=data["venue"], match=data["match"],
                                           tournament=data["tournament"], description=data["description"],
                                           agreed_price=data["agreed_price"], requester_contact=data["requester_contact"])
            messages.success(request, "وصل طلبك، وبنعلمك أول ما يرد.")
            return redirect(item.get_absolute_url())
        except services.ProError as error:
            form.add_error(None, str(error))
    return render(request, "professionals/hire.html", {"section": "pros", "form": form, "pro": pro})


@login_required
def requests_list(request):
    show = "sent" if request.user.is_organizer else request.GET.get("show", "received")  # organizers only send requests
    if show == "sent":
        items = ProRequest.objects.filter(requester=request.user)
    else:
        items = ProRequest.objects.filter(profile__user=request.user)
    items = items.select_related("profile__user", "requester", "tournament")
    page = Paginator(items, 20).get_page(request.GET.get("page"))
    section = "crew_requests" if request.user.is_organizer else "pro_me"
    return render(request, "professionals/requests.html", {"section": section, "page": page, "show": show})


@login_required
def request_detail(request, pk):
    item = get_object_or_404(ProRequest.objects.select_related("profile__user", "requester", "match", "tournament"), pk=pk)
    if not policy.can_view_request(request.user, item):
        raise Http404
    who = services.side(request.user, item)
    review = getattr(item, "review", None)
    return render(request, "professionals/request.html", {
        "section": "crew_requests" if request.user.is_organizer else "pro_me", "item": item, "who": who, "actions": services.actions(request.user, item),
        "contact": services.contact_visible(request.user, item), "review": review,
        "can_review": who == "requester" and item.status == ProRequest.Status.COMPLETED and review is None,
    })


@login_required
@require_POST
def request_move(request, pk):
    item = get_object_or_404(ProRequest, pk=pk)
    if not policy.can_view_request(request.user, item):
        raise Http404
    try:
        services.move(request.user, item, request.POST.get("to", ""), request.POST.get("note", ""))
        messages.success(request, "تحدّث الطلب.")
    except services.ProError as error:
        messages.error(request, str(error))
    return redirect(item.get_absolute_url())


@login_required
@require_POST
def review(request, pk):
    item = get_object_or_404(ProRequest, pk=pk)
    if not policy.can_view_request(request.user, item):
        raise Http404
    try:
        services.add_review(request.user, item, int(request.POST.get("rating") or 0), request.POST.get("comment", ""))
        messages.success(request, "شكرًا على تقييمك ⭐")
    except (services.ProError, ValueError) as error:
        messages.error(request, str(error) if isinstance(error, services.ProError) else "اختر تقييم من ١ إلى ٥.")
    return redirect(_back(request, item.get_absolute_url()))


@login_required
@require_POST
def report_review(request, pk):
    item = get_object_or_404(ProReview, pk=pk)
    try:
        services.report_review(request.user, item, request.POST.get("reason", ""))
        messages.info(request, "وصل بلاغك للإدارة.")
    except services.ProError as error:
        messages.error(request, str(error))
    return redirect(item.profile.get_absolute_url())
