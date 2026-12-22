"""Phase 5 tournaments: creation, lifecycle and registration rules."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from notifications.models import Notification
from stadiums.tests import make_user
from teams.models import Membership

from . import services
from .models import Entry, Tournament, TournamentLog
from .services import TournamentError
from .testutils import CupCase, make_team


def form_data(**extra):
    today = timezone.localdate()
    data = {"name": "كأس الشتاء", "sport": "football", "city": "الرياض", "size": "5", "registration_closes": today + timedelta(days=3),
            "starts_on": today + timedelta(days=7), "min_teams": 4, "max_teams": 12, "min_players": 5, "seeding": "random",
            "entry_fee": 0}
    data.update(extra)
    return data


class CreationTests(CupCase):
    def test_only_organizers_create(self):
        self.client.force_login(make_user("pl"))
        self.assertEqual(self.client.get(reverse("tournaments:create")).status_code, 403)
        self.client.force_login(self.organizer)
        response = self.client.post(reverse("tournaments:create"), form_data())
        cup = Tournament.objects.get(name="كأس الشتاء")
        self.assertRedirects(response, reverse("tournaments:manage", args=[cup.pk]))
        self.assertEqual((cup.status, cup.max_teams, cup.min_teams), (Tournament.Status.DRAFT, 12, 4))
        self.assertTrue(TournamentLog.objects.filter(tournament=cup, action="created").exists())

    def test_form_validation(self):
        self.client.force_login(self.organizer)
        today = timezone.localdate()
        response = self.client.post(reverse("tournaments:create"), form_data(
            min_teams=10, max_teams=4, registration_opens=today + timedelta(days=5), max_players=3))
        for text in ("أقل عدد فرق", "بداية التسجيل", "الأقصى لازم"):
            self.assertContains(response, text)
        response = self.client.post(reverse("tournaments:create"), form_data(max_teams=40))
        self.assertFalse(Tournament.objects.filter(name="كأس الشتاء").exists())

    def test_other_organizer_cannot_manage(self):
        other = make_user("org2", User.Role.ORGANIZER)
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("tournaments:edit", args=[self.t.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("tournaments:manage", args=[self.t.pk])).status_code, 403)
        with self.assertRaises(TournamentError):
            services.open_registration(self.t, by=other)

    def test_draft_hidden(self):
        self.assertEqual(self.client.get(self.t.get_absolute_url()).status_code, 403)

    def test_cancel(self):
        teams, _ = self.enter(2)
        with self.assertRaisesMessage(TournamentError, "سبب"):
            services.cancel(self.t, by=self.organizer, reason=" ")
        with self.captureOnCommitCallbacks(execute=True):
            services.cancel(self.t, by=self.organizer, reason="ظروف الملعب")
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Tournament.Status.CANCELLED)
        self.assertTrue(Notification.objects.filter(user=teams[0].captain, event="tournament.cancelled").exists())
        with self.assertRaises(TournamentError):
            services.cancel(self.t, by=self.organizer, reason="مرة ثانية")


class RegistrationTests(CupCase):
    def test_window(self):
        team = make_team("a")
        with self.assertRaisesMessage(TournamentError, "مقفل"):  # still a draft
            services.register(self.t, team, by=team.captain)
        today = timezone.localdate()
        Tournament.objects.filter(pk=self.t.pk).update(registration_opens=today + timedelta(days=1))
        self.open()
        with self.assertRaisesMessage(TournamentError, "مقفل"):
            services.register(self.t, team, by=team.captain)
        services.register(self.t, team, by=team.captain, today=today + timedelta(days=1))
        other = make_team("b")
        with self.assertRaisesMessage(TournamentError, "مقفل"):
            services.register(self.t, other, by=other.captain, today=self.t.registration_closes + timedelta(days=1))

    def test_close_and_auto_close(self):
        self.open()
        services.close_registration(self.t, by=self.organizer)
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Tournament.Status.CLOSED)
        services.open_registration(self.t, by=self.organizer)
        Tournament.objects.filter(pk=self.t.pk).update(registration_closes=timezone.localdate() - timedelta(days=1))
        result = services.run_scheduled()
        self.t.refresh_from_db()
        self.assertEqual((result["closed"], self.t.status), (1, Tournament.Status.CLOSED))

    def test_eligibility(self):
        self.open()
        small = make_team("small", size=2)
        with self.assertRaisesMessage(TournamentError, "3"):
            services.register(self.t, small, by=small.captain)
        # Taqseema is football-only now, but a team saved before that with another sport is still refused.
        futsal = make_team("futsal", sport="futsal")
        with self.assertRaisesMessage(TournamentError, "البطولة لـكرة قدم"):
            services.register(self.t, futsal, by=futsal.captain)
        Tournament.objects.filter(pk=self.t.pk).update(max_players=3)
        self.t.refresh_from_db()
        big = make_team("big", size=4)
        with self.assertRaisesMessage(TournamentError, "كحد أعلى"):
            services.register(self.t, big, by=big.captain)
        first = make_team("first")
        services.register(self.t, first, by=first.captain)
        second = make_team("second")
        Membership.objects.filter(team=second).exclude(player=second.captain).first().delete()
        Membership.objects.create(team=second, player=first.memberships.exclude(player=first.captain).first().player)
        with self.assertRaisesMessage(TournamentError, "فريق واحد"):
            services.register(self.t, second, by=second.captain)
        inactive = make_team("inactive")
        inactive.is_active = False
        inactive.save()
        with self.assertRaisesMessage(TournamentError, "موقوف"):
            services.register(self.t, inactive, by=inactive.captain)

    def test_only_captain_and_no_duplicates(self):
        self.open()
        team = make_team("a")
        member = team.memberships.exclude(player=team.captain).first().player
        with self.assertRaisesMessage(TournamentError, "القائد"):
            services.register(self.t, team, by=member)
        services.register(self.t, team, by=team.captain)
        with self.assertRaisesMessage(TournamentError, "من قبل"):
            services.register(self.t, team, by=team.captain)

    def test_capacity(self):
        Tournament.objects.filter(pk=self.t.pk).update(max_teams=2)
        self.t.refresh_from_db()
        self.enter(2)
        late = make_team("late")
        with self.assertRaisesMessage(TournamentError, "اكتملت"):
            services.register(self.t, late, by=late.captain)

    def test_withdraw_keeps_history_and_allows_return(self):
        teams, entries = self.enter(1)
        team = teams[0]
        services.withdraw(self.t, team, by=team.captain)
        entries[0].refresh_from_db()
        self.assertEqual(entries[0].status, Entry.Status.WITHDRAWN)
        self.assertIsNotNone(entries[0].withdrawn_at)
        services.register(self.t, team, by=team.captain)
        self.assertEqual(self.t.entries.filter(team=team).count(), 2)

    def test_withdraw_blocked_after_draw(self):
        teams, _ = self.enter(2)
        self.draw()
        with self.assertRaisesMessage(TournamentError, "القرعة"):
            services.withdraw(self.t, teams[0], by=teams[0].captain)


class ApprovalTests(CupCase):
    def setUp(self):
        super().setUp()
        Tournament.objects.filter(pk=self.t.pk).update(requires_approval=True, max_teams=2)
        self.t.refresh_from_db()
        self.open()

    def test_pending_then_approved_or_rejected(self):
        a, b, c = make_team("a"), make_team("b"), make_team("c")
        with self.captureOnCommitCallbacks(execute=True):
            entry_a = services.register(self.t, a, by=a.captain)
        self.assertEqual(entry_a.status, Entry.Status.PENDING)
        self.assertTrue(Notification.objects.filter(user=self.organizer, event="tournament.request").exists())
        self.assertTrue(Notification.objects.filter(user=a.captain, event="tournament.submitted").exists())
        entry_b = services.register(self.t, b, by=b.captain)
        with self.assertRaisesMessage(TournamentError, "اكتملت"):  # pending entries hold their place
            services.register(self.t, c, by=c.captain)
        with self.assertRaises(TournamentError):
            services.decide(entry_a, by=a.captain, approve=True)
        with self.captureOnCommitCallbacks(execute=True):
            services.decide(entry_a, by=self.organizer, approve=True)
            services.decide(entry_b, by=self.organizer, approve=False, note="الفريق ناقص هويات")
        entry_b.refresh_from_db()
        self.assertEqual(entry_b.status, Entry.Status.REJECTED)
        self.assertTrue(Notification.objects.filter(user=b.captain, event="tournament.rejected", body__contains="هويات").exists())
        self.assertTrue(Notification.objects.filter(user=a.captain, event="tournament.approved").exists())
        with self.assertRaisesMessage(TournamentError, "انرد"):
            services.decide(entry_b, by=self.organizer, approve=True)
        services.register(self.t, c, by=c.captain)  # the rejected place is free again

    def test_pending_blocks_the_draw(self):
        for name in ("a", "b"):
            team = make_team(name)
            services.register(self.t, team, by=team.captain)
        with self.assertRaisesMessage(TournamentError, "تنتظر ردك"):
            services.preview(self.t, by=self.organizer)

    def test_decide_view_permissions(self):
        team = make_team("a")
        entry = services.register(self.t, team, by=team.captain)
        self.client.force_login(team.captain)
        self.client.post(reverse("tournaments:decide", args=[self.t.pk, entry.pk, "approve"]))
        entry.refresh_from_db()
        self.assertEqual(entry.status, Entry.Status.PENDING)
        self.client.force_login(self.organizer)
        self.client.post(reverse("tournaments:decide", args=[self.t.pk, entry.pk, "approve"]))
        entry.refresh_from_db()
        self.assertEqual(entry.status, Entry.Status.APPROVED)


class RegisterPageTests(CupCase):
    def test_page_explains_eligibility(self):
        self.open()
        small = make_team("small", size=2)
        self.client.force_login(small.captain)
        response = self.client.get(reverse("tournaments:register", args=[self.t.pk]))
        self.assertContains(response, "لازم يكون في فريقك")
        ready = make_team("ready", captain=small.captain)
        response = self.client.post(reverse("tournaments:register", args=[self.t.pk]), {"team": ready.pk})
        self.assertRedirects(response, self.t.get_absolute_url())
        self.assertTrue(self.t.approved_entries().filter(team=ready).exists())
