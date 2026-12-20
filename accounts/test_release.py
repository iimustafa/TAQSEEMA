"""Phase 8 checks: appearance themes, role gates on playing actions, privacy-aware passport links, homepage media."""
from django.template import Context, Template
from django.test import RequestFactory, TestCase
from django.urls import reverse

from professionals.tests.helpers import ProCase
from teams import services as team_services
from teams.models import Membership, Team

from .models import Profile, User
from .tests import make_user


class AppearanceTests(TestCase):
    def setUp(self):
        self.user = make_user("theme_fan")
        self.client.force_login(self.user)

    def test_default_theme_is_the_original_dark_design(self):
        self.assertEqual(self.user.profile.theme, Profile.Theme.DARK)
        response = self.client.get(reverse("home"))
        self.assertContains(response, 'data-theme="dark"')

    def test_saved_theme_is_rendered_on_every_page(self):
        response = self.client.post(reverse("accounts:appearance"), {"theme": "sand"})
        self.assertRedirects(response, reverse("accounts:appearance"))
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.theme, "sand")
        for name in ("home", "player:home", "notifications:center"):
            self.assertContains(self.client.get(reverse(name), follow=True), 'data-theme="sand"')

    def test_system_theme_renders_dark_until_the_browser_decides(self):
        self.client.post(reverse("accounts:appearance"), {"theme": "system"})
        response = self.client.get(reverse("home"))
        self.assertContains(response, 'data-theme="dark" data-theme-pref="system"')

    def test_fetch_save_and_reset(self):
        response = self.client.post(reverse("accounts:appearance"), {"theme": "light"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(response.json(), {"ok": True, "theme": "light"})
        self.client.post(reverse("accounts:appearance"), {"reset": "1"})
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.theme, Profile.Theme.DARK)

    def test_unknown_theme_is_refused(self):
        response = self.client.post(reverse("accounts:appearance"), {"theme": "neon"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(response.status_code, 400)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.theme, Profile.Theme.DARK)

    def test_next_cannot_redirect_off_site(self):
        response = self.client.post(reverse("accounts:appearance"), {"theme": "pitch", "next": "https://evil.example/"})
        self.assertRedirects(response, reverse("accounts:appearance"))

    def test_owner_gets_the_owner_layout(self):
        owner = make_user("owner_theme", role=User.Role.STADIUM_OWNER)
        self.client.force_login(owner)
        response = self.client.get(reverse("accounts:appearance"))
        self.assertTemplateUsed(response, "accounts/appearance_owner.html")

    def test_visitors_need_to_sign_in_to_save(self):
        self.client.logout()
        response = self.client.post(reverse("accounts:appearance"), {"theme": "light"})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])


class PlayingActionsAreForPlayersTests(TestCase):
    def setUp(self):
        self.captain = make_user("cap")
        self.team = team_services.create_team(captain=self.captain, name="الصقور", city="الرياض")
        Team.objects.filter(pk=self.team.pk).update(is_open=True)
        self.team.refresh_from_db()

    def test_scout_cannot_found_join_or_be_invited(self):
        scout = make_user("scout", role=User.Role.SCOUT)
        with self.assertRaises(team_services.TeamError):
            team_services.create_team(captain=scout, name="فريق الكشاف", city="الرياض")
        with self.assertRaises(team_services.TeamError):
            team_services.join_open_team(self.team, scout)
        with self.assertRaises(team_services.TeamError):
            team_services.invite(self.team, by=self.captain, player=scout)
        self.assertFalse(Membership.objects.filter(player=scout).exists())

    def test_organizer_and_provider_cannot_join(self):
        for role in (User.Role.ORGANIZER, User.Role.PROVIDER):
            user = make_user(f"desk_{role}", role=role)
            with self.assertRaises(team_services.TeamError):
                team_services.join_open_team(self.team, user)

    def test_owner_and_scout_are_sent_to_their_dashboard(self):
        for role, home in ((User.Role.STADIUM_OWNER, "/owner/"), (User.Role.SCOUT, "/scouting/")):
            user = make_user(f"gate_{role}", role=role)
            self.client.force_login(user)
            self.assertRedirects(self.client.get(reverse("teams:create")), home, fetch_redirect_response=False)
            response = self.client.post(reverse("teams:join", args=[self.team.pk]))
            self.assertRedirects(response, home, fetch_redirect_response=False)
            self.assertFalse(Membership.objects.filter(player=user).exists())

    def test_player_can_still_join(self):
        player = make_user("joiner")
        self.client.force_login(player)
        self.client.post(reverse("teams:join", args=[self.team.pk]))
        self.assertTrue(Membership.objects.filter(team=self.team, player=player).exists())


class PassportLinkTests(TestCase):
    template = Template("{% load passport %}<a{% passport_href person %}>x</a>")

    def render(self, person, viewer):
        request = RequestFactory().get("/")
        request.user = viewer
        return self.template.render(Context({"request": request, "person": person}))

    def test_link_follows_passport_privacy(self):
        player = make_user("private_one")
        viewer = make_user("viewer")
        self.assertIn('href="/p/private_one/"', self.render(player, viewer))
        Profile.objects.filter(user=player).update(passport_visibility=Profile.Visibility.PRIVATE)
        player.profile.refresh_from_db()
        self.assertNotIn("href", self.render(player, viewer))
        self.assertIn("href", self.render(player, player))  # always for the player themself

    def test_scout_without_consent_gets_no_link(self):
        player = make_user("talent")
        scout = make_user("watcher", role=User.Role.SCOUT)
        self.assertNotIn("href", self.render(player, scout))


class HomepageMediaTests(TestCase):
    def test_video_banner_uses_local_files_with_posters(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "data-reel")
        self.assertContains(response, "/static/video/Header.mp4")
        self.assertContains(response, 'poster="/static/video/Header-poster.jpg"')
        self.assertNotContains(response, "videos.pexels.com")
        self.assertNotContains(response, "images.unsplash.com")
        for label in ("دوّر مباراتك الجاية", "استكشف الملاعب", "انضم للمجتمع"):
            self.assertContains(response, label)

    def test_stadium_without_photo_shows_the_fallback(self):
        html = Template('{% include "stadiums/_cover.html" %}').render(Context({"stadium": type("S", (), {"cover": None, "name": "x"})()}))
        self.assertIn("img/stadium-fallback.jpg", html)

    def test_credits_page_lists_licences(self):
        response = self.client.get(reverse("credits"))
        self.assertContains(response, "CC BY-SA 4.0")
        self.assertContains(response, "commons.wikimedia.org")


class AdminPrivateFilesTests(ProCase):
    """Admin pages of models with private files must open without trying to build a public URL."""

    def setUp(self):
        super().setUp()  # private files go to a temporary folder
        self.staff = User.objects.create_superuser("boss", "boss@example.com", "Strong-pass-2026")
        self.client.force_login(self.staff)

    def test_jersey_and_recording_pages_open(self):
        from django.core.files.base import ContentFile
        from django.utils import timezone

        from kits.models import JerseyDesign
        from professionals.models import Recording

        design = JerseyDesign.objects.create(owner=self.staff, name="طقم")
        design.preview.save("p.png", ContentFile(b"png"), save=True)
        recording = Recording(user=self.staff, consent_at=timezone.now())
        recording.audio.save("a.webm", ContentFile(b"audio"), save=True)
        for name, pk in (("kits_jerseydesign", design.pk), ("professionals_recording", recording.pk)):
            response = self.client.get(reverse(f"admin:{name}_change", args=[pk]))
            self.assertEqual(response.status_code, 200, name)
            self.assertContains(response, "ملف خاص" if name.startswith("kits") else ".webm")

    def test_consent_and_votes_are_view_only(self):
        from django.contrib import admin as django_admin

        from matches.models import MvpVote, PlayerRating
        from scouting.models import PlayerPrivacy, ScoutAuditLog

        request = RequestFactory().get("/")
        request.user = self.staff
        for model in (PlayerPrivacy, PlayerRating, MvpVote, ScoutAuditLog):
            model_admin = django_admin.site._registry[model]
            self.assertFalse(model_admin.has_add_permission(request), model)
            self.assertFalse(model_admin.has_change_permission(request), model)
        self.assertFalse(django_admin.site._registry[ScoutAuditLog].has_delete_permission(request))
        self.assertTrue(django_admin.site._registry[PlayerRating].has_delete_permission(request))  # moderation


class PlayerPageCacheTests(TestCase):
    """The passport works its numbers out once per page, and nothing is kept between pages."""

    def test_cached_only_inside_a_page_and_same_answers(self):
        from unittest import mock

        from player import journey, stats

        player = make_user("cache_p")
        plain = (journey.tournament_games(player), stats.mvp_awards(player))
        with mock.patch.object(journey, "_tournament_games", wraps=journey._tournament_games) as cup, \
             mock.patch.object(stats, "_mvp_awards", wraps=stats._mvp_awards) as mvp:
            with journey.cached():
                inside = (journey.tournament_games(player), stats.mvp_awards(player))
                journey.tournament_games(player)
                stats.mvp_awards(player)
            self.assertEqual((cup.call_count, mvp.call_count), (1, 1))
            journey.tournament_games(player)
            self.assertEqual(cup.call_count, 2)  # outside a page: always fresh
        self.assertEqual(plain, inside)

    def test_passport_page_still_opens(self):
        player = make_user("cache_q")
        self.client.force_login(player)
        self.assertEqual(self.client.get(reverse("passport", args=[player.username])).status_code, 200)
        from player import journey

        self.assertIsNone(journey._MEMO.get())
