from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from accounts.models import User
from notifications.models import Notification
from professionals import licensing
from professionals.models import Kind, ProfessionalProfile, RefereeAttempt, RefereeLicense, RefereeQuestion, RefereeTest, Specialty

from .helpers import ProCase, person


class LicenseCase(ProCase):
    def setUp(self):
        super().setUp()
        call_command("seed_referee_academy", stdout=open("/dev/null", "w"))
        self.test = RefereeTest.objects.get(role__slug="role-assistant")
        self.referee = person("hakam", role=User.Role.PROVIDER)
        self.admin = get_user_model().objects.create_superuser("boss", "boss@example.com", "x-Strong-pass-123")

    def register(self, test=None, **extra):
        self.client.force_login(self.referee)
        data = {"display_name": "حكم الشمال", "city": "الرياض", "years_experience": 4, "availability": "available",
                "is_published": "on", "license_test": (test or self.test).pk}
        data.update(extra)
        return self.client.post(reverse("professionals:edit", args=["referee"]), data)

    def take(self, correct=True):
        self.client.post(reverse("professionals:referee_start", args=[self.test.pk]))
        attempt = RefereeAttempt.objects.get(user=self.referee, test=self.test, status="in_progress")
        data = {}
        for a in attempt.answers.select_related("question"):
            data[f"choice-{a.pk}"] = a.question.choices.filter(is_correct=correct).first().pk
        self.client.post(reverse("professionals:attempt", args=[attempt.pk]), data)
        attempt.refresh_from_db()
        return attempt


class SeedTests(LicenseCase):
    def test_seed_is_complete_and_runs_twice_without_duplicates(self):
        count = RefereeQuestion.objects.count()
        call_command("seed_referee_academy", stdout=open("/dev/null", "w"))
        self.assertEqual(RefereeQuestion.objects.count(), count)
        self.assertEqual(RefereeTest.objects.filter(role__isnull=False, is_active=True).count(), 4)
        for question in RefereeQuestion.objects.all():
            self.assertEqual(question.choices.filter(is_correct=True).count(), 1, question.prompt)
            self.assertTrue(question.topic.reference_url.startswith("https://www.theifab.com/laws/latest/"))
        for test in RefereeTest.objects.filter(role__isnull=False):
            self.assertGreaterEqual(test.pool().count(), test.question_count, test.title)


class FlowTests(LicenseCase):
    def take_in(self, test, correct=True):
        self.test = test
        return self.take(correct)

    def test_passing_issues_the_certificate_at_once(self):
        page = self.register()
        self.assertRedirects(page, reverse("professionals:license") + f"#field-{self.test.pk}", fetch_redirect_response=False)
        license = RefereeLicense.objects.get(profile__user=self.referee)
        self.assertEqual(license.status, "test")
        self.assertContains(self.client.get(reverse("professionals:license")), "ابدأ الاختبار")

        attempt = self.take(correct=True)
        self.assertTrue(attempt.passed)
        license.refresh_from_db()
        self.assertEqual((license.status, license.attempt_id), ("approved", attempt.pk))
        self.assertTrue(license.number.startswith("TQ-REF-"))
        self.assertIsNone(license.decided_by)  # nobody had to approve it
        self.assertIn(self.test.role, license.profile.specialties.all())
        self.assertTrue(Notification.objects.filter(user=self.referee, title__startswith="مبروك! شهادتك جاهزة").exists())
        result = self.client.get(reverse("professionals:attempt", args=[attempt.pk]))
        self.assertContains(result, "صدرت شهادتك")
        self.assertContains(result, license.get_certificate_url())

        cert = self.client.get(license.get_certificate_url())
        self.assertContains(cert, "مراد الشهري")
        self.assertContains(cert, license.number)
        self.assertContains(cert, "حكم الشمال" if not self.referee.get_full_name() else self.referee.get_full_name())
        self.assertContains(cert, "logo-mark.svg")

    def test_every_passed_field_gets_its_own_certificate(self):
        self.register()
        self.take()
        var = RefereeTest.objects.get(role__slug="role-var")
        self.take_in(var)
        numbers = list(RefereeLicense.objects.filter(profile__user=self.referee, status="approved").values_list("number", flat=True))
        self.assertEqual(len(numbers), 2)
        self.assertEqual(len(set(numbers)), 2)
        page = self.client.get(reverse("professionals:license"))
        for number in numbers:
            self.assertContains(page, number)
        # a field already certified is not offered again on the form
        form = self.client.get(reverse("professionals:edit", args=["referee"]))
        self.assertNotRegex(form.content.decode(), rf'name="license_test" value="{var.pk}"')
        self.assertRegex(form.content.decode(), r'name="license_test" value="\d+"')

    def test_failing_gives_no_certificate_and_a_retake(self):
        self.register()
        attempt = self.take(correct=False)
        self.assertFalse(attempt.passed)
        license = RefereeLicense.objects.get(profile__user=self.referee)
        self.assertEqual((license.status, license.number), ("test", None))
        self.assertContains(self.client.get(reverse("professionals:license")), "أعد الاختبار")
        with self.assertRaises(licensing.LicenseError):
            licensing.issue(license)
        self.take(correct=True)
        license.refresh_from_db()
        self.assertEqual(license.status, "approved")

    def test_staff_can_revoke_and_reissue(self):
        self.register()
        self.take()
        license = RefereeLicense.objects.get(profile__user=self.referee)
        number = license.number
        self.client.force_login(self.admin)
        url = reverse("admin:professionals_refereelicense_changelist")
        self.client.post(url, {"action": "reject", "_selected_action": [license.pk]})
        license.refresh_from_db()
        self.assertEqual(license.status, "rejected")
        self.client.force_login(self.referee)
        self.assertEqual(self.client.get(license.get_certificate_url()).status_code, 404)
        self.take()  # passing again does not undo a staff decision
        license.refresh_from_db()
        self.assertEqual(license.status, "rejected")
        self.client.force_login(self.admin)
        self.client.post(url, {"action": "approve", "_selected_action": [license.pk]})
        license.refresh_from_db()
        self.assertEqual((license.status, license.number), ("approved", number))

    def test_pass_before_registering_is_certified_on_registration(self):
        self.client.force_login(self.referee)
        self.take()
        self.assertFalse(RefereeLicense.objects.exists())
        self.register()
        self.assertEqual(RefereeLicense.objects.get(profile__user=self.referee, test=self.test).status, "approved")

    def test_certificate_hidden_from_strangers_of_unpublished_profiles(self):
        self.register(is_published="")
        self.take()
        license = RefereeLicense.objects.get(profile__user=self.referee)
        url = license.get_certificate_url()
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 404)  # profile not published
        ProfessionalProfile.objects.filter(pk=license.profile_id).update(is_published=True)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(reverse("professionals:certificate", args=["TQ-REF-2026-000000"])).status_code, 404)

    def test_admin_home_shows_the_referee_desk(self):
        self.client.force_login(self.admin)
        home = self.client.get(reverse("admin:index"))
        self.assertContains(home, "شهادة صادرة")
        self.assertContains(home, "https://www.theifab.com/laws/latest/offside/")
        self.assertContains(home, "https://inside.fifa.com/refereeing")

    def test_test_page_is_the_interactive_quiz(self):
        self.register()
        self.client.post(reverse("professionals:referee_start", args=[self.test.pk]))
        attempt = RefereeAttempt.objects.get(user=self.referee, test=self.test)
        page = self.client.get(reverse("professionals:attempt", args=[attempt.pk]))
        self.assertContains(page, "data-quiz")
        self.assertContains(page, "data-quiz-review")
        self.assertContains(page, "data-deadline")

    def test_field_choice_only_for_referees(self):
        self.client.force_login(self.referee)
        self.assertNotContains(self.client.get(reverse("professionals:edit", args=["photographer"])), "license_test")
        self.assertContains(self.client.get(reverse("professionals:edit", args=["referee"])), 'name="license_test"')
        self.assertTrue(Specialty.objects.filter(slug="role-var").exists())
        self.assertFalse(RefereeLicense.objects.filter(profile__kind=Kind.PHOTOGRAPHER).exists())
