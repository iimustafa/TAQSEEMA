from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.views import View

from .models import Profile, User
from .permissions import RoleRequiredMixin, role_required

PASSWORD = "Strong-pass-2026"


def make_user(username="ali", role=User.Role.PLAYER, phone=None, **extra):
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=PASSWORD, role=role, phone=phone, **extra
    )


class UserModelTests(TestCase):
    def test_profile_created_automatically(self):
        user = make_user()
        self.assertTrue(Profile.objects.filter(user=user).exists())

    def test_has_role(self):
        owner = make_user("owner", role=User.Role.STADIUM_OWNER)
        self.assertTrue(owner.has_role(User.Role.STADIUM_OWNER))
        self.assertFalse(owner.has_role(User.Role.PLAYER))
        self.assertTrue(owner.is_stadium_owner)

    def test_staff_passes_every_role(self):
        staff = make_user("staff", is_staff=True)
        self.assertTrue(staff.has_role(User.Role.ORGANIZER))

    def test_profile_completion(self):
        profile = make_user().profile
        self.assertEqual(profile.completion, 0)
        profile.city = "الرياض"
        profile.position = Profile.Position.FORWARD
        profile.bio = "مهاجم سريع"
        self.assertEqual(profile.completion, 50)


class SignUpTests(TestCase):
    def data(self, **overrides):
        data = {
            "first_name": "مراد",
            "last_name": "الشهري",
            "email": "murad@example.com",
            "phone": "0551234567",
            "role": User.Role.PLAYER,
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        data.update(overrides)
        return data

    def test_signup_creates_user_and_logs_in(self):
        response = self.client.post(reverse("accounts:signup"), self.data())
        self.assertRedirects(response, reverse("accounts:profile_edit"))
        user = User.objects.get(phone="+966551234567")
        self.assertEqual(user.role, User.Role.PLAYER)
        self.assertTrue(user.username)
        self.assertNotIn("551234567", user.username)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_signup_with_owner_role(self):
        self.client.post(reverse("accounts:signup"), self.data(role=User.Role.STADIUM_OWNER))
        self.assertEqual(User.objects.get(phone="+966551234567").role, User.Role.STADIUM_OWNER)

    def test_duplicate_email_rejected(self):
        User.objects.create_user(username="other", email="murad@example.com", password=PASSWORD)
        response = self.client.post(reverse("accounts:signup"), self.data(email="MURAD@example.com"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(phone="+966551234567").exists())

    def test_phone_formats_are_normalized(self):
        for raw in ("551234567", "0551234567", "+966551234567", "00966 55 123 4567", "٠٥٥١٢٣٤٥٦٧"):
            User.objects.all().delete()
            self.client.logout()
            self.client.post(reverse("accounts:signup"), self.data(phone=raw))
            self.assertTrue(User.objects.filter(phone="+966551234567").exists(), raw)

    def test_phone_shown_without_country_code(self):
        self.client.force_login(make_user(phone="551234567"))
        self.assertContains(self.client.get(reverse("accounts:profile_edit")), 'value="551234567"')

    def test_invalid_phone_rejected(self):
        response = self.client.post(reverse("accounts:signup"), self.data(phone="12345"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_duplicate_phone_rejected(self):
        make_user("other", phone="0551234567")
        response = self.client.post(reverse("accounts:signup"), self.data(phone="+966551234567", email="new@example.com"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(phone="+966551234567").count(), 1)

    def test_invalid_role_rejected(self):
        response = self.client.post(reverse("accounts:signup"), self.data(role="admin"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(phone="+966551234567").exists())

    def test_logged_in_user_redirected_from_signup(self):
        self.client.force_login(make_user())
        self.assertRedirects(self.client.get(reverse("accounts:signup")), reverse("player:home"))


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = make_user(phone="0551234567")

    def test_login_with_phone(self):
        response = self.client.post(reverse("accounts:login"), {"method": "phone", "phone": "0551234567", "password": PASSWORD})
        self.assertRedirects(response, reverse("player:home"))

    def test_login_with_international_phone(self):
        response = self.client.post(reverse("accounts:login"), {"method": "phone", "phone": "+966 55 123 4567", "password": PASSWORD})
        self.assertRedirects(response, reverse("player:home"))

    def test_login_with_email(self):
        response = self.client.post(reverse("accounts:login"), {"method": "email", "email": "ALI@example.com", "password": PASSWORD})
        self.assertRedirects(response, reverse("player:home"))

    def test_chosen_method_decides_which_field_counts(self):
        # Email chosen: a phone left in the hidden phone box is ignored, and the email is required.
        response = self.client.post(reverse("accounts:login"), {"method": "email", "phone": "0551234567", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_bad_phone_is_explained(self):
        response = self.client.post(reverse("accounts:login"), {"method": "phone", "phone": "12345", "password": PASSWORD})
        self.assertIn("phone", response.context["form"].errors)

    def test_login_page_shows_saudi_prefix(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, "flag-sa.svg")
        self.assertContains(response, "+966")
        self.assertContains(response, 'value="email"')

    def test_wrong_password(self):
        response = self.client.post(reverse("accounts:login"), {"method": "phone", "phone": "0551234567", "password": "nope"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(response, "تأكد من الرقم وكلمة السر")

    def test_logout_requires_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("accounts:logout")), reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)


class ProfileViewTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_my_profile_requires_login(self):
        response = self.client.get(reverse("accounts:profile"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('accounts:profile')}")

    def test_public_profile(self):
        # A player's public page is the passport, which applies their privacy settings.
        response = self.client.get(reverse("accounts:public_profile", args=["ali"]))
        self.assertRedirects(response, reverse("passport", args=["ali"]))

    def test_inactive_profile_hidden(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.client.get(reverse("accounts:public_profile", args=["ali"])).status_code, 404)

    def test_edit_profile(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "username": "ali", "first_name": "علي",
                "last_name": "أحمد",
                "email": "ali@example.com",
                "phone": "0559876543",
                "city": "جدة",
                "date_of_birth_day": "1",
                "date_of_birth_month": "5",
                "date_of_birth_year": "2000",
                "position": Profile.Position.MIDFIELDER,
                "preferred_foot": Profile.Foot.LEFT,
                "skill_level": 4,
                "bio": "لاعب وسط",
            },
        )
        self.assertRedirects(response, reverse("accounts:profile"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "علي")
        self.assertEqual(self.user.phone, "+966559876543")
        self.assertEqual(self.user.profile.city, "جدة")
        self.assertEqual(self.user.profile.skill_level, 4)

    def test_skill_level_out_of_range(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {"username": "ali", "first_name": "a", "last_name": "b", "email": "ali@example.com", "phone": "0559876543", "skill_level": 9},
        )
        self.assertEqual(response.status_code, 200)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.skill_level, 3)

    def test_birth_date_from_selects(self):
        self.client.force_login(self.user)
        self.client.post(reverse("accounts:profile_edit"), {
            "username": "ali", "first_name": "علي", "last_name": "أحمد", "email": "ali@example.com", "phone": "559876543",
            "city": "الرياض", "date_of_birth_day": "9", "date_of_birth_month": "3", "date_of_birth_year": "2001",
            "position": "fwd", "preferred_foot": "right", "skill_level": 3, "bio": "مهاجم",
        })
        self.user.profile.refresh_from_db()
        self.assertEqual(str(self.user.profile.date_of_birth), "2001-03-09")

    def test_only_avatar_is_optional(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:profile_edit"), {
            "username": "ali", "first_name": "a", "last_name": "b", "email": "ali@example.com", "phone": "559876543", "skill_level": 3,
        })
        form = response.context["profile_form"]
        self.assertEqual(set(form.errors), {"city", "date_of_birth", "position", "preferred_foot", "bio"})
        self.assertFalse(form.fields["avatar"].required)

    def test_unknown_city_rejected(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:profile_edit"), {
            "username": "ali", "first_name": "a", "last_name": "b", "email": "ali@example.com", "phone": "559876543",
            "city": "لندن", "skill_level": 3,
        })
        self.assertEqual(response.status_code, 200)


class PermissionTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.player = make_user("player")
        self.owner = make_user("owner", role=User.Role.STADIUM_OWNER)

        class OwnersOnly(RoleRequiredMixin, View):
            allowed_roles = [User.Role.STADIUM_OWNER]

            def get(self, request):
                return HttpResponse("ok")

        @role_required(User.Role.STADIUM_OWNER)
        def owners_only(request):
            return HttpResponse("ok")

        self.cbv = OwnersOnly.as_view()
        self.fbv = owners_only

    def request_as(self, user):
        request = self.factory.get("/owners/")
        request.user = user
        return request

    def test_allowed_role_passes(self):
        self.assertEqual(self.cbv(self.request_as(self.owner)).status_code, 200)
        self.assertEqual(self.fbv(self.request_as(self.owner)).status_code, 200)

    def test_other_role_denied(self):
        with self.assertRaises(PermissionDenied):
            self.cbv(self.request_as(self.player))
        with self.assertRaises(PermissionDenied):
            self.fbv(self.request_as(self.player))

    def test_anonymous_redirected_to_login(self):
        from django.contrib.auth.models import AnonymousUser

        self.assertEqual(self.cbv(self.request_as(AnonymousUser())).status_code, 302)
        self.assertEqual(self.fbv(self.request_as(AnonymousUser())).status_code, 302)


class PagesTests(TestCase):
    def test_home(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "تقسيمة")

    def test_auth_pages_render(self):
        for name in ("accounts:login", "accounts:signup"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)


class OwnerAccountTests(TestCase):
    """A stadium owner's account is for running stadiums, not a player's account."""

    def setUp(self):
        self.owner = make_user("owner", role=User.Role.STADIUM_OWNER, phone="551110000")

    def test_login_lands_on_role_home(self):
        response = self.client.post(reverse("accounts:login"), {"method": "phone", "phone": "+966551110000", "password": PASSWORD})
        self.assertRedirects(response, reverse("owner:overview"))
        make_user("player", phone="552220000")
        self.client.logout()
        response = self.client.post(reverse("accounts:login"), {"method": "phone", "phone": "0552220000", "password": PASSWORD})
        self.assertRedirects(response, reverse("player:home"))

    def test_login_keeps_next(self):
        response = self.client.post(
            reverse("accounts:login") + "?next=/stadiums/mine/", {"method": "phone", "phone": "+966551110000", "password": PASSWORD},
        )
        self.assertRedirects(response, "/stadiums/mine/")

    def test_owner_signup_goes_to_dashboard(self):
        response = self.client.post(reverse("accounts:signup"), {
            "first_name": "خالد", "last_name": "الحربي", "phone": "553330000", "email": "k@example.com",
            "role": User.Role.STADIUM_OWNER, "password1": "Strong-pass-2026", "password2": "Strong-pass-2026",
        })
        self.assertRedirects(response, reverse("owner:overview"))

    def test_owner_profile_has_no_player_fields(self):
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(reverse("accounts:profile_edit")), reverse("owner:settings"))
        response = self.client.get(reverse("owner:settings"))
        self.assertNotIn("position", response.context["profile_form"].fields)
        response = self.client.post(reverse("owner:settings"), {
            "first_name": "خالد", "last_name": "الحربي", "email": "owner@example.com", "phone": "551110000",
            "city": "الرياض", "bio": "عندي ملعبين.", "notify_new_bookings": "on",
        })
        self.assertRedirects(response, reverse("owner:settings"))
        self.owner.profile.refresh_from_db()
        self.assertTrue(self.owner.profile.notify_new_bookings)
        self.assertFalse(self.owner.profile.notify_cancellations)
        response = self.client.get(reverse("accounts:profile"))
        self.assertNotContains(response, "جواز اللاعب")
        self.assertContains(response, "لوحة التحكم")

    def test_navbar_for_owner(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("home"))
        self.assertContains(response, reverse("owner:overview"))
        self.assertNotContains(response, "حجوزاتي")

    def test_owner_bookings_list_redirects_to_dashboard(self):
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(reverse("bookings:mine")), reverse("owner:overview"))


@override_settings(SITE_URL="https://taqseema.example")
class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = make_user(phone="0551234567")

    def request_link(self, email="ali@example.com"):
        from django.core import mail

        mail.outbox.clear()
        response = self.client.post(reverse("accounts:password_reset"), {"email": email})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        return mail.outbox

    def link_path(self, outbox):
        import re

        match = re.search(r"https://taqseema\.example(/accounts/password/reset/[^\s\"<]+/)", outbox[0].body)
        self.assertIsNotNone(match, outbox[0].body)
        return match.group(1)

    def test_login_page_links_to_reset(self):
        self.assertContains(self.client.get(reverse("accounts:login")), reverse("accounts:password_reset"))

    def test_full_flow(self):
        outbox = self.request_link("ALI@example.com")
        self.assertEqual(len(outbox), 1)
        self.assertEqual(outbox[0].to, [self.user.email])
        self.assertIn("رابط تغيير كلمة السر", outbox[0].subject)
        self.assertIn('dir="rtl"', outbox[0].alternatives[0][0])
        path = self.link_path(outbox)

        # Django swaps the token into the session and redirects to a "set-password" URL.
        response = self.client.get(path, follow=True)
        self.assertContains(response, "اختر كلمة سر جديدة")
        form_url = response.redirect_chain[-1][0]
        response = self.client.post(form_url, {"new_password1": "Fresh-pass-2027", "new_password2": "Fresh-pass-2027"})
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Fresh-pass-2027"))
        from django.core import mail
        self.assertIn("تغيّرت كلمة السر", mail.outbox[-1].subject)
        login = self.client.post(reverse("accounts:login"), {"method": "phone", "phone": "0551234567", "password": "Fresh-pass-2027"})
        self.assertRedirects(login, reverse("player:home"))

        # The link works once only.
        self.client.logout()
        self.assertContains(self.client.get(path, follow=True), "هالرابط ما عاد يشتغل")

    def test_unknown_email_looks_the_same_but_sends_nothing(self):
        self.assertEqual(len(self.request_link("nobody@example.com")), 0)

    def test_tampered_link(self):
        path = self.link_path(self.request_link())
        bad = path.rstrip("/")[:-3] + "xyz/"
        self.assertContains(self.client.get(bad, follow=True), "هالرابط ما عاد يشتغل")

    def test_mismatch_and_weak_password(self):
        response = self.client.get(self.link_path(self.request_link()), follow=True)
        form_url = response.redirect_chain[-1][0]
        response = self.client.post(form_url, {"new_password1": "Fresh-pass-2027", "new_password2": "Other-pass-2027"})
        self.assertContains(response, "كلمتين السر مو نفس بعض")
        response = self.client.post(form_url, {"new_password1": "12345678", "new_password2": "12345678"})
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))
