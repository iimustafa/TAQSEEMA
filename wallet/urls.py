"""The player's own card endpoints, under /me/wallet/."""
from django.urls import path

from . import views

app_name = "wallet_me"

urlpatterns = [
    path("add/", views.add_here, name="add"),
    path("card/reset/", views.card_reset, name="card_reset"),
    path("card/design/", views.set_design, name="design"),
]
