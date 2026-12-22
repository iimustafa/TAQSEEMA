import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from professionals import media

from . import catalog, schema, services
from .models import JerseyDesign

FILES = {"logo": "team_logo", "sponsor": "sponsor_logo", "front": "preview", "back": "preview_back"}


def _designers_allowed(view):
    """The customizer is for players, organizers and providers; stadium owners and scouts have their own areas."""
    def wrapper(request, *args, **kwargs):
        if request.user.is_stadium_owner:
            return redirect("owner:overview")
        if request.user.is_scout:
            return redirect("scouting:dashboard")
        return view(request, *args, **kwargs)

    wrapper.__name__ = view.__name__
    return login_required(wrapper)


def _get(request, pk, *, edit=False):
    design = get_object_or_404(JerseyDesign.objects.select_related("team", "owner"), pk=pk)
    allowed = services.can_edit(request.user, design) if edit else services.can_view(request.user, design)
    if not allowed:
        raise Http404
    return design


@_designers_allowed
def design_list(request):
    designs = services.visible_to(request.user)
    return render(request, "kits/list.html", {"section": "kits", "designs": designs, "preset_groups": _preset_groups()})


def _preset_groups():
    return [{"label": label, "presets": [p for p in catalog.PRESETS if p["group"] == key]} for key, label in catalog.PRESET_GROUPS]


def _editor(request, design, preset=None):
    from teams.models import Team

    teams = Team.objects.filter(memberships__player=request.user, is_active=True).distinct()
    team_rows = [{"id": t.pk, "name": t.name, "leader": t.is_leader(request.user),
                  "logo": t.logo.url if t.logo and t.is_leader(request.user) else ""} for t in teams]
    preset_name = ""
    if preset is not None:
        preset_name = next((p["label"] for p in catalog.PRESETS if p["id"] == request.GET.get("preset")), "")
    files = {}
    if design is not None:
        for key, field in FILES.items():
            if key in ("logo", "sponsor") and getattr(design, field):
                files[key] = reverse("kits:file", args=[design.pk, key])
    return render(request, "kits/editor.html", {
        "section": "kits", "design": design, "teams": teams,
        "catalog": catalog.as_json(), "catalog_raw": catalog,
        "config": design.config if design is not None else (preset or catalog.DEFAULT_CONFIG),
        "boot": {"teams": team_rows, "files": files,
                 "save_url": reverse("kits:save", args=[design.pk]) if design else reverse("kits:create_save"),
                 "name": design.name if design else preset_name, "team": design.team_id if design else None,
                 "visibility": design.visibility if design else "private"},
    })


@_designers_allowed
def create(request):
    # ?preset=… starts from a ready-made kit (an unknown id simply starts blank).
    return _editor(request, None, preset=catalog.preset_config(request.GET.get("preset", "")))


@_designers_allowed
def edit(request, pk):
    return _editor(request, _get(request, pk, edit=True))


@_designers_allowed
@require_POST
def save(request, pk=None):
    """Called by the editor with fetch (multipart): the config as JSON plus optional files."""
    design = _get(request, pk, edit=True) if pk else None
    try:
        config = json.loads(request.POST.get("config", "{}"))
    except ValueError:
        return JsonResponse({"error": "بيانات التصميم مو صحيحة."}, status=400)
    try:
        design = services.save(
            request.user, design=design, name=request.POST.get("name", ""), config=config,
            team_id=request.POST.get("team") or None, visibility=request.POST.get("visibility", "private"),
            team_logo=request.FILES.get("team_logo"), sponsor_logo=request.FILES.get("sponsor_logo"),
            use_team_logo=request.POST.get("use_team_logo") == "1",
            remove_team_logo=request.POST.get("remove_team_logo") == "1",
            remove_sponsor_logo=request.POST.get("remove_sponsor_logo") == "1",
            preview=request.FILES.get("preview"), preview_back=request.FILES.get("preview_back"),
        )
    except services.KitError as error:
        return JsonResponse({"error": str(error)}, status=400)
    files = {key: reverse("kits:file", args=[design.pk, key]) for key, field in FILES.items() if getattr(design, field)}
    return JsonResponse({"ok": True, "id": design.pk, "detail_url": design.get_absolute_url(),
                         "edit_url": reverse("kits:edit", args=[design.pk]), "save_url": reverse("kits:save", args=[design.pk]),
                         "files": files})


@_designers_allowed
def detail(request, pk):
    design = _get(request, pk)
    rows, colors = schema.summary(schema.clean(design.config))
    return render(request, "kits/detail.html", {
        "section": "kits", "design": design, "rows": rows, "colors": colors,
        "can_edit": services.can_edit(request.user, design), "is_owner": request.user.pk == design.owner_id,
        "requests": design.service_requests.select_related("service", "service__provider") if request.user.pk == design.owner_id else [],
    })


@_designers_allowed
@require_POST
def duplicate(request, pk):
    try:
        copy = services.duplicate(request.user, _get(request, pk))
    except services.KitError as error:
        messages.error(request, str(error))
        return redirect("kits:detail", pk)
    messages.success(request, "انسخ التصميم. عدّل عليه براحتك.")
    return redirect("kits:edit", copy.pk)


@_designers_allowed
@require_POST
def delete(request, pk):
    design = _get(request, pk)
    try:
        services.delete(request.user, design)
    except services.KitError as error:
        messages.error(request, str(error))
        return redirect("kits:detail", pk)
    messages.success(request, "انحذف التصميم.")
    return redirect("kits:list")


@login_required
def file(request, pk, which):
    if which not in FILES:
        raise Http404
    design = _get(request, pk)
    field = getattr(design, FILES[which])
    if not field:
        raise Http404
    response = media.serve(field, request, content_type="image/png")
    response["Cache-Control"] = "private, max-age=60"
    return response


@login_required
def spec(request, pk):
    """A downloadable specification for a designer: every setting, colour codes and the file list. A brief, not a
    production file."""
    design = _get(request, pk)
    config = schema.clean(design.config)
    rows, colors = schema.summary(config)
    data = {
        "taqseema_jersey_design": 1, "note": "معاينة تصميم من تقسيمة، مو ملف تصنيع جاهز.",
        "name": design.name, "owner": design.owner.get_full_name() or design.owner.username,
        "team": design.team.name if design.team else "", "updated_at": design.updated_at.isoformat(),
        "summary": dict(rows), "colors": dict(colors), "config": config,
        "files": {key: request.build_absolute_uri(reverse("kits:file", args=[design.pk, key]))
                  for key, field in FILES.items() if getattr(design, field)},
    }
    response = HttpResponse(json.dumps(data, ensure_ascii=False, indent=2), content_type="application/json; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="taqseema-kit-{design.pk}.json"'
    return response
