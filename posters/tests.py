import io
import shutil
import tempfile
from datetime import time, timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import User
from bookings.services import create_booking
from matches.services import join_match, open_match, update_match
from stadiums.tests import local, make_stadium, make_user
from tournaments.models import Tournament

from . import backgrounds
from .data import match_data, tournament_data
from .models import GeneratedPoster
from .render import LAYOUTS, SIZES, ar, render, wrap, font

MEDIA = tempfile.mkdtemp(prefix="taqseema-posters-")


def png_size(data):
    return Image.open(io.BytesIO(data)).size


@override_settings(MEDIA_ROOT=MEDIA, SITE_URL="https://taqseema.test")
class PosterSetup(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.organizer = make_user("org", phone="554000001")
        self.stadium = make_stadium(self.owner, name="ملعب النخبة", hours=(time(16), time(23)), price_per_hour=Decimal("200"))
        day = timezone.localdate() + timedelta(days=3)
        booking = create_booking(player=self.organizer, stadium=self.stadium, day=day, start=local(day, 20), slot_count=1)
        self.match = open_match(booking=booking, by=self.organizer, title="مباراة الخميس", fee=Decimal("25"), capacity=10)
        join_match(self.match, make_user("p1", phone="554000002"))
        today = timezone.localdate()
        self.tournament = Tournament.objects.create(
            name="كأس تقسيمة", organizer=self.organizer, city="الرياض", starts_on=today + timedelta(days=10),
            registration_closes=today + timedelta(days=5), max_teams=8, min_players=5, entry_fee=Decimal("300"),
            prize="٥٠٠٠ ريال", status=Tournament.Status.OPEN,
        )


class DataTests(PosterSetup):
    def test_match_data_is_real(self):
        data = match_data(self.match)
        self.assertEqual(data.title, "مباراة الخميس")
        self.assertEqual(data.price, "25 ر.س")
        self.assertEqual(data.stat[0], "8")  # 10 places, organizer + one player joined
        self.assertIn(("الملعب", "ملعب النخبة"), data.facts)
        self.assertEqual(data.url, f"https://taqseema.test{self.match.get_absolute_url()}")
        self.assertEqual(data.date_big, str(timezone.localtime(self.match.start).day))

    def test_tournament_data_is_real(self):
        data = tournament_data(self.tournament)
        self.assertEqual(data.title, "كأس تقسيمة")
        self.assertEqual(data.stat[0], "0/8")
        self.assertIn(("الجائزة", "٥٠٠٠ ريال"), data.facts)
        self.assertTrue(data.price.startswith("300 ر.س"))
        self.assertIn("سجّل فريقك", data.action)
        self.tournament.status = Tournament.Status.FINISHED
        finished = tournament_data(self.tournament)
        self.assertIn("تابع البطولة", finished.action)
        self.assertNotIn("آخر يوم للتسجيل", [k for k, _ in finished.facts])

    def test_free_match(self):
        self.match.fee = Decimal("0")
        self.assertEqual(match_data(self.match).price, "مجانًا")

    def test_fingerprint_changes_with_data(self):
        before = match_data(self.match).fingerprint
        self.assertEqual(before, match_data(self.match).fingerprint)
        join_match(self.match, make_user("p2", phone="554000003"))
        self.assertNotEqual(before, match_data(type(self.match).objects.get(pk=self.match.pk)).fingerprint)


class RenderTests(PosterSetup):
    def test_all_sizes_and_layouts(self):
        data = match_data(self.match)
        for size, (w, h, _) in SIZES.items():
            for layout in LAYOUTS:
                self.assertEqual(png_size(render(data, size, layout)), (w, h), (size, layout))

    def test_variants_differ(self):
        data = tournament_data(self.tournament)
        self.assertNotEqual(render(data, "square", "spotlight", 0), render(data, "square", "spotlight", 1))

    def test_unknown_options_rejected(self):
        with self.assertRaises(ValueError):
            render(match_data(self.match), "huge", "spotlight")

    def test_arabic_is_shaped_and_reordered(self):
        shaped = ar("تقسيمة")
        self.assertNotEqual(shaped, "تقسيمة")  # joined presentation forms, visual order
        self.assertTrue(all("ﹰ" <= c <= "﻿" for c in shaped))

    def test_long_title_wraps_and_truncates(self):
        lines = wrap("كلمة " * 60, font("bold", 100), 900, 2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))

    def test_background_picture_is_used_under_the_text(self):
        picture = Image.new("RGB", (500, 800), "#FF0000")
        plain = render(match_data(self.match), "story", "spotlight")
        painted = render(match_data(self.match), "story", "spotlight", background=picture)
        self.assertNotEqual(plain, painted)


class StudioTests(PosterSetup):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.organizer)
        self.studio = reverse("posters:studio", args=["match", self.match.pk])

    def test_studio_and_preview(self):
        response = self.client.get(self.studio)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "صمّم بوستر المباراة")
        preview = self.client.get(reverse("posters:preview", args=["match", self.match.pk]) + "?size=story&layout=ticket")
        self.assertEqual(preview["Content-Type"], "image/png")
        self.assertEqual(png_size(preview.content), (1080, 1920))
        self.assertFalse(GeneratedPoster.objects.exists())  # previews are not saved

    def test_preview_download_header(self):
        response = self.client.get(reverse("posters:preview", args=["match", self.match.pk]) + "?download=1")
        self.assertIn("attachment", response["Content-Disposition"])

    def test_save_download_delete(self):
        self.client.post(reverse("posters:save", args=["match", self.match.pk]), {"layout": "pitch", "size": "square"})
        poster = GeneratedPoster.objects.get()
        self.assertEqual((poster.layout, poster.size, poster.background), ("pitch", "square", "design"))
        self.assertEqual(poster.created_by, self.organizer)
        download = self.client.get(reverse("posters:download", args=[poster.pk]))
        self.assertEqual(png_size(b"".join(download.streaming_content)), (1080, 1080))
        self.client.post(reverse("posters:delete", args=[poster.pk]))
        self.assertFalse(GeneratedPoster.objects.exists())

    def test_saved_poster_marked_stale_after_change(self):
        self.client.post(reverse("posters:save", args=["match", self.match.pk]), {})
        self.assertNotContains(self.client.get(self.studio), "البيانات تغيّرت")
        update_match(self.match, by=self.organizer, title="عنوان جديد", capacity=10, fee=Decimal("25"))
        self.assertContains(self.client.get(self.studio), "البيانات تغيّرت")

    def test_tournament_studio(self):
        url = reverse("posters:preview", args=["tournament", self.tournament.pk])
        self.assertEqual(png_size(self.client.get(url + "?size=post").content), (1080, 1350))

    def test_permissions(self):
        player = make_user("p9", phone="554000009")
        self.client.force_login(player)
        self.assertEqual(self.client.get(self.studio).status_code, 403)
        self.assertEqual(self.client.get(reverse("posters:preview", args=["match", self.match.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("posters:save", args=["match", self.match.pk])).status_code, 403)
        self.client.force_login(self.organizer)
        self.client.post(reverse("posters:save", args=["match", self.match.pk]), {})
        poster = GeneratedPoster.objects.get()
        self.client.force_login(player)
        self.assertEqual(self.client.get(reverse("posters:download", args=[poster.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("posters:delete", args=[poster.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("posters:studio", args=["team", 1])).status_code, 404)

    def test_staff_can_make_posters(self):
        staff = make_user("staff", phone="554000010")
        staff.is_staff = True
        staff.save()
        self.client.force_login(staff)
        self.assertEqual(self.client.get(self.studio).status_code, 200)

    def test_links_from_event_pages(self):
        self.assertContains(self.client.get(self.match.get_absolute_url()), self.studio)
        self.assertContains(self.client.get(self.tournament.get_absolute_url()),
                            reverse("posters:studio", args=["tournament", self.tournament.pk]))


class AIBackgroundTests(PosterSetup):
    def test_off_by_default(self):
        self.assertFalse(backgrounds.enabled())
        self.assertIsNone(backgrounds.ai_background((1080, 1350)))

    @override_settings(POSTER_IMAGE_PROVIDER="openai", POSTER_IMAGE_API_KEY="k", POSTER_IMAGE_BASE_URL="https://img.test/v1",
                       POSTER_IMAGE_MODEL="m")
    def test_failure_falls_back_to_design(self):
        self.client.force_login(self.organizer)
        with mock.patch.object(backgrounds, "_post", side_effect=TimeoutError):
            response = self.client.post(reverse("posters:save", args=["match", self.match.pk]), {"background": "ai"}, follow=True)
        self.assertContains(response, "بخلفية التصميم")
        self.assertEqual(GeneratedPoster.objects.get().background, "design")

    @override_settings(POSTER_IMAGE_PROVIDER="openai", POSTER_IMAGE_API_KEY="k", POSTER_IMAGE_BASE_URL="https://img.test/v1",
                       POSTER_IMAGE_MODEL="m")
    def test_ai_background_used(self):
        import base64

        buffer = io.BytesIO()
        Image.new("RGB", (64, 96), "#123456").save(buffer, "PNG")
        reply = {"data": [{"b64_json": base64.b64encode(buffer.getvalue()).decode()}]}
        self.client.force_login(self.organizer)
        with mock.patch.object(backgrounds, "_post", return_value=reply) as call:
            self.client.post(reverse("posters:save", args=["match", self.match.pk]), {"background": "ai", "size": "story"})
        self.assertEqual(GeneratedPoster.objects.get().background, "ai")
        payload = call.call_args.args[1]
        self.assertIn("No text", payload["prompt"])  # the model is never asked to write the poster's words
