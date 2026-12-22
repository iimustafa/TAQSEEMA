from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views
from .forms import NewPasswordForm, ResetRequestForm

app_name = "accounts"

urlpatterns = [
    path("signup/", views.SignUpView.as_view(), name="signup"),
    path("login/", views.TaqseemaLoginView.as_view(), name="login"),
    path("logout/", views.TaqseemaLogoutView.as_view(), name="logout"),
    # Forgotten password: ask for the email -> link sent -> choose a new password -> done.
    path("password/forgot/", auth_views.PasswordResetView.as_view(
        form_class=ResetRequestForm, template_name="accounts/password_reset.html",
        success_url=reverse_lazy("accounts:password_reset_done"),
    ), name="password_reset"),
    path("password/forgot/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="accounts/password_reset_done.html",
    ), name="password_reset_done"),
    path("password/reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        form_class=NewPasswordForm, template_name="accounts/password_reset_confirm.html",
        success_url=reverse_lazy("accounts:password_reset_complete"),
    ), name="password_reset_confirm"),
    path("password/reset/done/", auth_views.PasswordResetCompleteView.as_view(
        template_name="accounts/password_reset_complete.html",
    ), name="password_reset_complete"),
    path("profile/", views.my_profile, name="profile"),
    path("profile/edit/", views.profile_edit, name="profile_edit"),
    path("appearance/", views.appearance, name="appearance"),
    path("phone/", views.phone_link, name="phone"),
    path("go/<slug:area>/", views.role_entry, name="role_entry"),
    path("u/<str:username>/", views.PublicProfileView.as_view(), name="public_profile"),
]
