"""The home-screen card and what it loads, under /wallet/."""
from django.urls import path

from . import views

app_name = "wallet"

urlpatterns = [
    path("add/<str:token>/", views.add_by_link, name="add"),
    path("img/taqseema-icon-<int:size>.png", views.icon, name="icon"),
    path("img/icon-<int:size>.png", views.icon),  # the address before the rebrand, for anything that still asks for it
    path("card/sw.js", views.card_worker, name="card_worker"),
    path("card/<str:serial>/<str:key>/", views.card_page, name="card"),
    path("card/<str:serial>/<str:key>/manifest.webmanifest", views.card_manifest, name="card_manifest"),
    path("card/<str:serial>/<str:key>/photo.png", views.picture, name="picture"),
]
