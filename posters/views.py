"""Poster studio: preview a poster live, try other variations, save it, download it.

Previews are rendered on request and not stored; only "save" writes a file. All text comes from the event's
real data (data.py) and is drawn by the template renderer (render.py).
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import backgrounds, services
from .models import GeneratedPoster
from .render import ACCENTS, LAYOUTS, SIZES


def _options(source):
    layout = source.get("layout") if source.get("layout") in LAYOUTS else "spotlight"
    size = source.get("size") if source.get("size") in SIZES else "post"
    try:
        variant = int(source.get("variant") or 0) % len(ACCENTS)
    except ValueError:
        variant = 0
    return layout, size, variant


def _subject(request, kind, pk):
    subject = services.subject_for(kind, pk)
    if not services.can_make(subject, request.user):
        raise PermissionDenied("البوستر يسويه منظم المباراة أو البطولة.")
    return subject


@login_required
def studio(request, kind, pk):
    subject = _subject(request, kind, pk)
    layout, size, variant = _options(request.GET)
    current = services.data_for(kind, subject).fingerprint
    saved = GeneratedPoster.objects.filter(**{kind: subject}).order_by("-created_at")
    preview = reverse("posters:preview", args=[kind, pk]) + f"?layout={layout}&size={size}&variant={variant}"
    return render(request, "posters/studio.html", {
        "section": "matches" if kind == "match" else "tournaments", "kind": kind, "subject": subject,
        "layout": layout, "size": size, "variant": variant, "next_variant": (variant + 1) % len(ACCENTS),
        "layouts": LAYOUTS, "sizes": {k: v[2] for k, v in SIZES.items()}, "preview": preview,
        "saved": [(p, p.fingerprint != current) for p in saved], "ai_ready": backgrounds.enabled(),
    })


@login_required
def preview(request, kind, pk):
    subject = _subject(request, kind, pk)
    layout, size, variant = _options(request.GET)
    png, _, _ = services.draw(kind, subject, size=size, layout=layout, variant=variant)
    response = HttpResponse(png, content_type="image/png")
    response["Cache-Control"] = "private, no-store"
    if request.GET.get("download"):
        response["Content-Disposition"] = f'attachment; filename="taqseema-{kind}-{pk}-{size}.png"'
    return response


@login_required
@require_POST
def save(request, kind, pk):
    subject = _subject(request, kind, pk)
    layout, size, variant = _options(request.POST)
    want_ai = request.POST.get("background") == "ai"
    poster, used_ai = services.save(kind, subject, request.user, size=size, layout=layout, variant=variant, use_ai=want_ai)
    if want_ai and not used_ai:
        messages.info(request, "ما قدرنا نجيب خلفية بالذكاء الاصطناعي، فحفظنا البوستر بخلفية التصميم.")
    else:
        messages.success(request, "حفظنا البوستر. تقدر تنزله من تحت.")
    return redirect(reverse("posters:studio", args=[kind, pk]) + f"?layout={layout}&size={size}&variant={variant}#saved")


def _own_poster(request, poster_pk):
    poster = get_object_or_404(GeneratedPoster.objects.select_related("match", "tournament"), pk=poster_pk)
    if not services.can_make(poster.subject, request.user):
        raise PermissionDenied("هالبوستر لمنظم المباراة أو البطولة.")
    return poster


@login_required
def download(request, poster_pk):
    poster = _own_poster(request, poster_pk)
    name = f"taqseema-{poster.kind}-{poster.subject.pk}-{poster.size}.png"
    return FileResponse(poster.image.open("rb"), as_attachment=True, filename=name, content_type="image/png")


@login_required
@require_POST
def delete(request, poster_pk):
    poster = _own_poster(request, poster_pk)
    kind, pk = poster.kind, poster.subject.pk
    poster.image.delete(save=False)
    poster.delete()
    messages.success(request, "حذفنا البوستر.")
    return redirect(reverse("posters:studio", args=[kind, pk]) + "#saved")
