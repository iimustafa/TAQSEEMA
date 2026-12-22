"""The player's passport card.

Every endpoint that touches a card works on request.user, a short-lived signed phone link, or the card's own
secret link; none takes a player id, so one player can't reach another's card.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET, require_POST

from . import data, designs, images, services


# ---- opening the card on the phone ----

@require_GET
def add_by_link(request, token):
    """Opened by the phone camera from the QR code on the player's passport page."""
    user = services.user_from_phone_link(token)
    if user is None:
        return render(request, "wallet/add.html", {"expired": True}, status=410)
    return redirect(services.card_url(data.membership(user)))


@login_required
@require_GET
def add_here(request):
    """The same, for a player who is logged in on the phone (where an expired code sends them)."""
    if not data.eligible(request.user):
        return redirect(request.user.home_url)
    return redirect(services.card_url(data.membership(request.user)))


@login_required
@require_POST
def set_design(request):
    if not data.eligible(request.user):
        raise Http404
    try:
        design = services.set_design(request.user, request.POST.get("design", ""))
    except ValueError:
        return JsonResponse({"error": "تصميم غير معروف"}, status=400) if _wants_json(request) else redirect("player:passport")
    if _wants_json(request):
        record = data.membership(request.user)
        return JsonResponse({"design": design, "qr": designs.qr(services.card_url(record), design)})
    messages.success(request, "تمام، تغيّر تصميم جوازك.")
    return redirect(reverse("player:passport") + "#wallet")


def _wants_json(request):
    return "application/json" in request.headers.get("Accept", "")


@login_required
@require_POST
def card_reset(request):
    if not data.eligible(request.user):
        raise Http404
    services.reset_card_key(request.user)
    messages.success(request, "ألغينا رابط بطاقتك القديم. أي بطاقة محفوظة على شاشة جوال بتوقف، وصوّر الرمز الجديد عشان تضيفها من جديد.")
    return redirect("player:passport")


# ---- the home-screen card ----

def _private(response):
    response["Cache-Control"] = "private, no-cache"
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "no-referrer"
    return response


@require_GET
def card_page(request, serial, key):
    """The player's card as a full-screen page they add to the iPhone home screen. Anyone without the secret
    link gets 404; the page shows only what the public passport shows."""
    record = services.record_from_card(serial, key)
    if record is None:
        raise Http404
    card = data.content(record.user, record)
    design = designs.resolve(record.design)
    return _private(render(request, "wallet/card.html", {
        "card": card, "serial": serial, "key": key, "design": design, "bar": designs.bar_colour(design),
        # Scanning the card opens this same card (built from the address it was opened on, so it works behind a
        # tunnel or a custom domain), not the passport. The code takes the card's colours.
        "qr": designs.qr(services.link_here(request, request.path), design),
        "device": services.device_kind(request),
    }))


@require_GET
def card_manifest(request, serial, key):
    record = services.record_from_card(serial, key)
    if record is None:
        raise Http404
    start = reverse("wallet:card", args=[serial, key])
    return _private(JsonResponse({
        "name": "جوازي · تقسيمة", "short_name": "جوازي", "lang": "ar", "dir": "rtl",
        "start_url": start, "scope": start, "display": "standalone",
        "background_color": "#07060B", "theme_color": "#07060B",
        "icons": [{"src": reverse("wallet:icon", args=[size]), "sizes": f"{size}x{size}", "type": "image/png"} for size in (192, 512)],
    }, content_type="application/manifest+json", json_dumps_params={"ensure_ascii": False}))


@require_GET
@cache_control(public=True, max_age=604800)
def icon(request, size):
    if size not in (180, 192, 512):
        raise Http404
    return HttpResponse(images.app_icon(size), content_type="image/png")


@require_GET
def card_worker(request):
    """Keeps the last card on the phone so it opens without internet (network first, cache as fallback)."""
    script = """
const CACHE = "taqseema-card-v1";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(
  caches.keys()
    .then((names) => Promise.all(names.filter((n) => n.includes("-card-") && n !== CACHE).map((n) => caches.delete(n))))
    .then(() => self.clients.claim())
));
self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET") return;
  e.respondWith(fetch(e.request).then((res) => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
    return res;
  }).catch(() => caches.match(e.request)));
});
"""
    response = HttpResponse(script, content_type="application/javascript")
    response["Cache-Control"] = "no-cache"
    return response


@require_GET
def picture(request, serial, key):
    """The player's photo (or initials) for their card; only with the card's secret link."""
    record = services.record_from_card(serial, key)
    if record is None:
        raise Http404
    body = images.player_picture(record.user.profile.avatar or None, record.user.initials, 660)
    return _private(HttpResponse(body, content_type="image/png"))
