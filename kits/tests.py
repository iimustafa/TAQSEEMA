import io
import json
from datetime import time, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import User
from market.models import Category, Service, ServiceRequest
from market.services import MarketError, act, place_request
from professionals.tests.helpers import ProCase
from stadiums.tests import make_user
from teams.models import Membership
from teams.services import create_team

from . import catalog, schema, services
from .models import JerseyDesign


def png(size=(300, 300), color=(200, 30, 60, 255), name="logo.png"):
    buf = io.BytesIO()
    Image.new("RGBA", size, color).save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


def config(**changes):
    data = json.loads(json.dumps(catalog.DEFAULT_CONFIG))
    data.update(changes)
    return data


class SchemaTests(ProCase):
    def test_defaults_are_valid(self):
        self.assertEqual(schema.clean(catalog.DEFAULT_CONFIG)["template"], "vstripes")

    def test_rejects_bad_values(self):
        bad = [
            config(template="lasers"), config(collar="cape"), config(number="123"), config(number="ab"),
            config(colors={**catalog.DEFAULT_CONFIG["colors"], "main": "red"}),
            config(colors={**catalog.DEFAULT_CONFIG["colors"], "main": "#12345g"}),
            config(player_name="<script>"), config(name_size=500), config(density=99), "not a dict",
        ]
        for value in bad:
            with self.assertRaises(schema.DesignError, msg=value):
                schema.clean(value)

    def test_unknown_keys_dropped_and_missing_filled(self):
        cleaned = schema.clean({"template": "hoops", "evil": "x"})
        self.assertNotIn("evil", cleaned)
        self.assertEqual(cleaned["collar"], catalog.DEFAULT_CONFIG["collar"])
        self.assertEqual(cleaned["template"], "hoops")

    def test_summary(self):
        rows, colors = schema.summary(schema.clean(config(player_name="سالم", number="7")))
        self.assertIn(("اسم اللاعب", "سالم"), rows)
        self.assertEqual(len(colors), len(catalog.COLOR_KEYS))


class DesignServiceTests(ProCase):
    def setUp(self):
        super().setUp()
        self.captain = make_user("cap")
        self.member = make_user("mem")
        self.outsider = make_user("out")
        self.team = create_team(captain=self.captain, name="صقور", city="الرياض")
        Membership.objects.create(team=self.team, player=self.member)

    def test_save_and_permissions(self):
        design = services.save(self.member, name="طقمنا", config=config(), team_id=self.team.pk, visibility="team",
                               team_logo=png(), preview=png((800, 980), name="front.png"))
        self.assertEqual(design.kit_type, "home")
        self.assertTrue(design.team_logo.name.startswith("kits/logos/"))
        self.assertTrue(services.can_view(self.captain, design))  # team visibility
        self.assertTrue(services.can_edit(self.captain, design))  # team leader
        self.assertFalse(services.can_view(self.outsider, design))
        other_member = make_user("mem2")
        Membership.objects.create(team=self.team, player=other_member)
        self.assertTrue(services.can_view(other_member, design))
        self.assertFalse(services.can_edit(other_member, design))
        with self.assertRaises(services.KitError):
            services.save(other_member, design=design, name="x", config=config())
        with self.assertRaises(services.KitError):  # only the owner deletes
            services.delete(self.captain, design)

    def test_private_design_and_team_rules(self):
        design = services.save(self.outsider, name="خاص", config=config())
        self.assertFalse(services.can_view(self.member, design))
        with self.assertRaises(services.KitError):  # not a member of that team
            services.save(self.outsider, name="x", config=config(), team_id=self.team.pk)
        with self.assertRaises(services.KitError):  # team visibility needs a team
            services.save(self.outsider, name="x", config=config(), visibility="team")
        with self.assertRaises(services.KitError):
            services.save(self.outsider, name="  ", config=config())

    def test_logo_validation(self):
        with self.assertRaises(services.KitError):
            services.save(self.member, name="x", config=config(), team_logo=SimpleUploadedFile("a.png", b"nope"))
        big = SimpleUploadedFile("big.png", b"0" * (3 * 1024 * 1024), content_type="image/png")
        with self.assertRaises(services.KitError):
            services.save(self.member, name="x", config=config(), team_logo=big)

    def test_team_logo_only_for_leaders(self):
        self.team.logo.save("t.png", png(), save=True)
        with self.assertRaises(services.KitError):
            services.save(self.member, name="x", config=config(), team_id=self.team.pk, use_team_logo=True)
        design = services.save(self.captain, name="x", config=config(), team_id=self.team.pk, use_team_logo=True)
        self.assertTrue(design.team_logo)

    def test_duplicate_and_delete(self):
        design = services.save(self.member, name="أصلي", config=config(number="9"), sponsor_logo=png())
        copy = services.duplicate(self.member, design)
        self.assertEqual(copy.config["number"], "9")
        self.assertTrue(copy.sponsor_logo)
        self.assertNotEqual(copy.sponsor_logo.name, design.sponsor_logo.name)
        with self.assertRaises(services.KitError):
            services.duplicate(self.outsider, design)
        services.delete(self.member, design)
        self.assertFalse(JerseyDesign.objects.filter(pk=design.pk).exists())
        self.assertTrue(JerseyDesign.objects.filter(pk=copy.pk).exists())


class DesignViewTests(ProCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("designer_user")
        self.client.force_login(self.user)

    def test_editor_and_save_endpoint(self):
        self.assertEqual(self.client.get(reverse("kits:create")).status_code, 200)
        response = self.client.post(reverse("kits:create_save"), {
            "name": "طقم الدوري", "config": json.dumps(config(player_name="سالم")), "visibility": "private",
            "preview": png((800, 980), name="front.png"), "preview_back": png((800, 980), name="back.png"),
        })
        data = response.json()
        self.assertTrue(data["ok"])
        design = JerseyDesign.objects.get(pk=data["id"])
        self.assertEqual(design.config["player_name"], "سالم")
        self.assertIn("front", data["files"])
        self.assertEqual(self.client.get(reverse("kits:file", args=[design.pk, "front"])).status_code, 200)
        bad = self.client.post(reverse("kits:save", args=[design.pk]), {"name": "x", "config": json.dumps(config(number="999"))})
        self.assertEqual(bad.status_code, 400)
        self.assertIn("error", bad.json())
        self.assertEqual(self.client.post(reverse("kits:save", args=[design.pk]), {"name": "x", "config": "{bad"}).status_code, 400)

    def test_other_users_cannot_reach_a_private_design(self):
        design = services.save(self.user, name="سري", config=config(), preview=png((800, 980)))
        self.client.force_login(make_user("nosy"))
        for url in (reverse("kits:detail", args=[design.pk]), reverse("kits:edit", args=[design.pk]),
                    reverse("kits:spec", args=[design.pk]), reverse("kits:file", args=[design.pk, "front"])):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.post(reverse("kits:delete", args=[design.pk])).status_code, 404)
        self.assertTrue(JerseyDesign.objects.filter(pk=design.pk).exists())

    def test_spec_download_is_a_brief_not_a_production_file(self):
        design = services.save(self.user, name="مواصفات", config=config())
        response = self.client.get(reverse("kits:spec", args=[design.pk]))
        self.assertEqual(response["Content-Disposition"], f'attachment; filename="taqseema-kit-{design.pk}.json"')
        data = json.loads(response.content)
        self.assertIn("مو ملف تصنيع", data["note"])
        self.assertEqual(data["colors"]["اللون الأساسي"], catalog.DEFAULT_CONFIG["colors"]["main"])

    def test_list_detail_duplicate_delete_pages(self):
        design = services.save(self.user, name="قائمتي", config=config())
        self.assertContains(self.client.get(reverse("kits:list")), "قائمتي")
        self.assertContains(self.client.get(design.get_absolute_url()), "معاينة للتصميم، مو ملف تصنيع")
        response = self.client.post(reverse("kits:duplicate", args=[design.pk]))
        copy = JerseyDesign.objects.exclude(pk=design.pk).get()
        self.assertRedirects(response, reverse("kits:edit", args=[copy.pk]))
        self.assertRedirects(self.client.post(reverse("kits:delete", args=[design.pk])), reverse("kits:list"))

    def test_owners_and_scouts_are_sent_to_their_areas(self):
        self.client.force_login(make_user("own", User.Role.STADIUM_OWNER))
        self.assertEqual(self.client.get(reverse("kits:list")).status_code, 302)
        self.client.force_login(make_user("sc", User.Role.SCOUT))
        self.assertEqual(self.client.get(reverse("kits:create")).status_code, 302)


class DesignerRequestTests(ProCase):
    def setUp(self):
        super().setUp()
        self.designer = make_user("kitpro", User.Role.PROVIDER)
        self.player = make_user("customer")
        self.service = Service.objects.create(provider=self.designer, category=Category.KIT_DESIGNER, title="تصميم أطقم",
                                              description="x", city="جدة", pricing=Service.Pricing.QUOTE, delivery_days=5)
        self.design = services.save(self.player, name="طقم الحارة", config=config(number="4"), preview=png((800, 980)))
        self.tomorrow = timezone.localdate() + timedelta(days=1)

    def send(self, **extra):
        data = {"needed_on": self.tomorrow, "details": "نبي ١٢ طقم", "design": self.design}
        data.update(extra)
        with self.captureOnCommitCallbacks(execute=True):
            return place_request(self.service, by=self.player, **data)

    def test_design_attached_with_snapshot_and_visible_to_designer(self):
        item = self.send()
        self.assertEqual(item.design_snapshot["config"]["number"], "4")
        self.assertTrue(services.can_view(self.designer, self.design))  # the designer it was sent to
        self.assertFalse(services.can_view(make_user("other_designer", User.Role.PROVIDER), self.design))
        self.client.force_login(self.designer)
        self.assertEqual(self.client.get(reverse("kits:file", args=[self.design.pk, "front"])).status_code, 200)
        page = self.client.get(item.get_absolute_url())
        self.assertContains(page, "طقم الحارة")
        self.assertContains(page, "اطلب تعديل على التصميم")

    def test_revision_and_quote_workflow(self):
        item = self.send()
        with self.captureOnCommitCallbacks(execute=True):
            item = act(self.designer, item, "revision", note="كبّر الرقم")
        self.assertEqual(item.status, ServiceRequest.Status.PENDING)
        services.save(self.player, design=self.design, name=self.design.name, config=config(number="4", number_size=130))
        with self.captureOnCommitCallbacks(execute=True):
            item = act(self.player, item, "resend_design")
        self.assertEqual(item.design_snapshot["config"]["number_size"], 130)
        with self.captureOnCommitCallbacks(execute=True):
            item = act(self.designer, item, "quote", price=Decimal("900"))
            item = act(self.player, item, "accept_quote")
        self.assertEqual(item.status, ServiceRequest.Status.CONFIRMED)
        self.assertEqual(item.agreed_price, Decimal("900"))

    def test_designs_only_go_to_kit_designers_and_only_your_own(self):
        photographer = Service.objects.create(provider=self.designer, category=Category.PHOTOGRAPHER, title="تصوير",
                                              description="x", city="جدة", price=100)
        with self.assertRaises(MarketError):
            with self.captureOnCommitCallbacks(execute=True):
                place_request(photographer, by=self.player, needed_on=self.tomorrow, details="x", design=self.design,
                              start_time=time(20))
        someone = make_user("someone")
        with self.assertRaises(MarketError):
            place_request(self.service, by=someone, needed_on=self.tomorrow, details="x", design=self.design)

    def test_deleted_design_keeps_the_snapshot(self):
        item = self.send()
        services.delete(self.player, self.design)
        item.refresh_from_db()
        self.assertIsNone(item.design)
        self.assertEqual(item.design_snapshot["name"], "طقم الحارة")
        self.client.force_login(self.designer)
        self.assertContains(self.client.get(item.get_absolute_url()), "صاحب الطلب حذف التصميم")
