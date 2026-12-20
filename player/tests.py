from datetime import time, timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from bookings.services import create_booking
from matches.models import Match
from matches.services import join_match, open_match, rate_player, vote_mvp
from stadiums.tests import local, make_stadium, make_user
from teams.services import create_team

from . import stats


class PlayerAreaTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("ali", first_name="محمد")
        self.mate = make_user("mate")
        stadium = make_stadium(self.owner, hours=(time(16), time(23)), price_per_hour=Decimal("200"))
        day = timezone.localdate() + timedelta(days=1)
        booking = create_booking(player=self.player, stadium=stadium, day=day, start=local(day, 20), slot_count=1)
        self.match = open_match(booking=booking, by=self.player, capacity=10)
        join_match(self.match, self.mate)

    def finish(self, hours_ago=1):
        end = timezone.now() - timedelta(hours=hours_ago)
        Match.objects.filter(pk=self.match.pk).update(start=end - timedelta(hours=1), end=end)
        self.match.refresh_from_db()

    def test_home(self):
        self.client.force_login(self.player)
        response = self.client.get(reverse("player:home"))
        self.assertContains(response, "<span data-greet>أهلًا</span>، محمد")
        self.assertContains(response, "جاهز لمباراتك القادمة؟")
        self.assertContains(response, "جمّع الربع، وابدأ التقسيمة")

    def test_owner_goes_to_dashboard(self):
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(reverse("player:home")), reverse("owner:overview"))

    def test_stats_after_a_match(self):
        create_team(captain=self.player, name="صقور", city="الرياض")
        self.finish()
        rate_player(self.match, rater=self.mate, rated=self.player, score=4)
        vote_mvp(self.match, voter=self.mate, nominee=self.player)
        self.finish(hours_ago=50)
        summary = stats.summary(self.player)
        self.assertEqual(summary["played"], 1)
        self.assertEqual(summary["rating"], 4)
        self.assertEqual(summary["mvp"], 1)
        self.assertEqual(summary["teams"], 1)
        self.assertEqual(summary["attendance"], 100)

    def test_passport_is_public(self):
        response = self.client.get(reverse("passport", args=[self.player.username]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "جواز اللاعب")

    def test_pages_load(self):
        self.client.force_login(self.player)
        for name in ("player:settings", "bookings:mine", "matches:list", "teams:mine",
                     "tournaments:list", "market:list", "accounts:profile", "accounts:profile_edit"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_settings_saves_preferences(self):
        self.client.force_login(self.player)
        self.client.post(reverse("player:settings"), {"save_prefs": "1"})
        self.player.profile.refresh_from_db()
        self.assertFalse(self.player.profile.notify_email)
        self.assertFalse(self.player.profile.notify_sms)
