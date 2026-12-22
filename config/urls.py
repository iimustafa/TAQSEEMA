from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve
from django.views.generic import TemplateView

from notifications import views as notification_views
from player.views import passport
from stadiums.views import home

admin.site.site_header = "إدارة تقسيمة"
admin.site.site_title = "تقسيمة"
admin.site.index_title = "لوحة التحكم"
_admin_index = admin.site.index


def _admin_home(request, extra_context=None):
    """The admin home with Taqseema's headline numbers and the list of things waiting for a staff decision."""
    from accounts.admin_dashboard import context

    return _admin_index(request, {**context(request), **(extra_context or {})})


admin.site.index = _admin_home

urlpatterns = [
    path("", home, name="home"),
    path("credits/", TemplateView.as_view(template_name="credits.html"), name="credits"),
    path("stadiums/", include("stadiums.urls")),
    path("bookings/", include("bookings.urls")),
    path("accounts/", include("accounts.urls")),
    path("owner/", include("owner.urls")),
    path("me/scouts/", include("scouting.player_urls")),
    path("me/wallet/", include("wallet.urls")),
    path("wallet/", include("wallet.public_urls")),
    path("me/", include("player.urls")),
    path("p/<str:username>/", passport, name="passport"),
    path("matches/", include("matches.urls")),
    path("teams/", include("teams.urls")),
    path("tournaments/", include("tournaments.urls")),
    path("market/", include("market.urls")),
    path("kits/", include("kits.urls")),
    path("assistant/", include("assistant.urls")),
    path("posters/", include("posters.urls")),
    path("scouting/", include("scouting.urls")),
    path("pro/", include("professionals.urls")),
    path("notifications/", include("notifications.urls")),
    path("manifest.webmanifest", notification_views.manifest, name="manifest"),
    path("sw.js", notification_views.service_worker, name="service_worker"),
    path("offline/", notification_views.offline, name="offline"),
    path("admin/", admin.site.urls),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif settings.SERVE_MEDIA:
    urlpatterns += [re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT})]
