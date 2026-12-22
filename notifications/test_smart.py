"""Role-based routing, preferences, the notification center, Web Push and the installable app."""
import json
import os
from datetime import time, timedelta
from decimal import Decimal
from unittest import mock

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from bookings.services import create_booking
from matches.models import Match
from matches.services import join_match, leave_match, open_match, update_match
from stadiums.models import Stadium
from stadiums.tests import PASSWORD, local, make_stadium, make_user

from . import preferences, push, routing
from .categories import relevant
from .models import Notification, NotificationPreference, PushSubscription
from .services import notify, notify_many, safe_url

K = Notification.Kind
PRIVATE, PUBLIC = push.new_vapid_keys()
PUSH_ON = override_settings(
    WEBPUSH_VAPID_PUBLIC_KEY=PUBLIC, WEBPUSH_VAPID_PRIVATE_KEY=PRIVATE, WEBPUSH_VAPID_SUBJECT="mailto:ops@example.com",
    WEBPUSH_BACKGROUND=False,
)
APPLE = "https://web.push.apple.com/QGuQyavXut"
GOOGLE = "https://fcm.googleapis.com/fcm/send/abc:def"


def device_keys():
    key = ec.generate_private_key(ec.SECP256R1())
    return push.b64e(push._public_bytes(key)), push.b64e(os.urandom(16))


def subscribe(user, endpoint=APPLE):
    p256dh, auth = device_keys()
    return PushSubscription.objects.create(user=user, endpoint=endpoint, p256dh=p256dh, auth=auth)


def bodies(user):
    return list(Notification.objects.filter(user=user).values_list("body", flat=True))


def titles(user):
    return list(Notification.objects.filter(user=user).values_list("title", flat=True))


class Setup(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.other_owner = make_user("owner2", User.Role.STADIUM_OWNER)
        self.organizer = make_user("org")
        self.player = make_user("player")
        self.scout = make_user("scout", User.Role.SCOUT)
        self.admin = make_user("admin", is_staff=True)
        self.stadium = make_stadium(self.owner, hours=(time(16), time(23)), price_per_hour=Decimal("200"))
        self.day = timezone.localdate() + timedelta(days=2)

    def book(self, player=None, hour=20):
        with self.captureOnCommitCallbacks(execute=True):
            return create_booking(player=player or self.organizer, stadium=self.stadium, day=self.day,
                                  start=local(self.day, hour), slot_count=1)

    def open_match(self, capacity=4):
        return open_match(booking=self.book(), by=self.organizer, capacity=capacity)


class RoleRoutingTests(Setup):
    def test_player_and_organizer_each_get_their_own_side(self):
        match = self.open_match()
        join_match(match, self.player)
        self.assertIn("أنت في التشكيلة! جهّز نفسك ⚽", titles(self.player))
        self.assertIn("لاعب جديد دخل معكم، العدد يزيد ⚽", titles(self.organizer))
        self.assertTrue(any(b.startswith(f"{self.player} دخل ") for b in bodies(self.organizer)))
        self.assertFalse(Notification.objects.filter(user=self.owner, kind=K.MATCH).exists())  # owner: not a match note
        self.assertFalse(Notification.objects.filter(user=self.player, title__contains="دخل معكم").exists())

    def test_organizer_hears_full_once_and_waitlist_and_leave(self):
        match = self.open_match(capacity=2)
        join_match(match, self.player)
        late = make_user("late")
        join_match(match, late)
        leave_match(match, self.player)
        organizer = titles(self.organizer)
        self.assertEqual(organizer.count("كمّلنا! مباراتك اكتملت ✅"), 1)
        self.assertIn("فيه لاعب مدفّي الدكة ينتظر يدخل ⏳", organizer)
        self.assertIn("لاعب انسحب من المباراة", organizer)
        said = " ".join(bodies(self.organizer))
        self.assertIn(f"{late} على الدكة", said)
        self.assertIn(f"{self.player} انسحب من", said)

    def test_match_update_reaches_players_not_organizer(self):
        match = self.open_match()
        join_match(match, self.player)
        update_match(match, by=self.organizer, capacity=6, fee=0)
        self.assertIn("المنظم غيّر في المباراة، شيّك قبل تجي 📝", titles(self.player))
        self.assertNotIn("المنظم غيّر في المباراة، شيّك قبل تجي 📝", titles(self.organizer))

    def test_owner_hears_only_about_own_stadium(self):
        self.book(player=self.player)
        mine = Notification.objects.filter(user=self.owner)
        self.assertTrue(mine.filter(kind=K.STADIUM, title__startswith="جاك حجز جديد").exists())
        self.assertFalse(Notification.objects.filter(user=self.other_owner).exists())
        self.assertFalse(Notification.objects.filter(user=self.owner, kind=K.BOOKING).exists())

    def test_admin_gets_stadium_submissions_and_owner_gets_decision(self):
        stadium = make_stadium(self.owner, status=Stadium.Status.PENDING, name="ملعب جديد")
        routing.stadium_submitted(stadium)
        self.assertTrue(Notification.objects.filter(user=self.admin, kind=K.ADMIN).exists())
        self.assertFalse(Notification.objects.filter(user=self.player, kind=K.ADMIN).exists())
        self.assertFalse(Notification.objects.filter(user=self.owner, kind=K.ADMIN).exists())
        stadium.status = Stadium.Status.APPROVED
        routing.stadium_decided(stadium)
        self.assertIn("مبروك! اعتمدنا ملعبك، يلا نبدأ 🏟️", titles(self.owner))

    def test_stadium_create_view_alerts_admins(self):
        self.client.force_login(self.owner)
        with mock.patch("stadiums.views.StadiumForm") as form:
            stadium = Stadium(owner=self.owner, name="ملعب", city="الرياض", district="النرجس", price_per_hour=100)
            form.return_value.is_valid.return_value = True
            form.return_value.save.return_value = stadium
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(reverse("stadiums:create"), {})
        self.assertTrue(Notification.objects.filter(user=self.admin, event="stadium.submitted").exists())

    def test_irrelevant_category_never_delivered(self):
        self.assertIsNone(notify(self.scout, K.BOOKING, "حجز"))
        self.assertIsNone(notify(self.owner, K.MATCH, "مباراة"))
        self.assertIsNone(notify(self.player, K.ADMIN, "إدارة"))
        self.assertIsNotNone(notify(self.scout, K.SCOUT, "كشافين"))
        self.assertIsNotNone(notify(self.owner, K.SECURITY, "أمان"))

    def test_one_notification_per_user_even_through_two_relationships(self):
        sent = notify_many([self.player, self.player, self.organizer], K.TEAM, "فريق", exclude=[self.organizer])
        self.assertEqual(len(sent), 1)
        self.assertEqual(Notification.objects.filter(title="فريق").count(), 1)

    def test_relevant_categories_by_role(self):
        self.assertNotIn("stadium", relevant(self.player))
        self.assertIn("stadium", relevant(self.owner))
        self.assertNotIn("bookings", relevant(self.owner))
        self.assertEqual(relevant(self.scout), ["scouting", "platform", "security"])
        self.assertIn("admin", relevant(self.admin))

    def test_tournament_organizer_and_team_events(self):
        from teams.models import Team
        from teams.services import create_team, leave_team, remove_member
        from tournaments.models import Tournament
        from tournaments.services import register

        organizer = make_user("t_org", User.Role.ORGANIZER)
        tournament = Tournament.objects.create(organizer=organizer, name="كأس الحي", city="الرياض", status=Tournament.Status.OPEN,
                                               starts_on=timezone.localdate() + timedelta(days=10),
                                               registration_closes=timezone.localdate() + timedelta(days=5), max_teams=4, min_players=1)
        team = create_team(captain=self.player, name="الصقور")
        member = make_user("member")
        team.memberships.create(player=member)
        with self.captureOnCommitCallbacks(execute=True):
            register(tournament, team, by=self.player)
        self.assertIn("فريق جديد دخل البطولة 🔥", titles(organizer))
        self.assertTrue(any(b.startswith(f"{team} دخل {tournament}") for b in bodies(organizer)))
        with self.captureOnCommitCallbacks(execute=True):
            leave_team(team, member)
        self.assertIn(f"{member} طلع من {team}", titles(self.player))
        team.memberships.create(player=member)
        with self.captureOnCommitCallbacks(execute=True):
            remove_member(team, by=self.player, player=member)
        self.assertIn(f"القائد شالك من {team}", titles(member))
        self.assertIsInstance(team, Team)

    def test_password_change_is_a_security_notification(self):
        self.client.force_login(self.player)
        self.client.post(reverse("player:settings"), {"change_password": "1", "old_password": PASSWORD,
                                                       "new_password1": "N3w-pass-98765", "new_password2": "N3w-pass-98765"})
        self.assertTrue(User.objects.get(pk=self.player.pk).check_password("N3w-pass-98765"))
        self.assertTrue(Notification.objects.filter(user=self.player, kind=K.SECURITY).exists())


class PreferenceTests(Setup):
    def test_category_off_sends_nothing(self):
        preferences.save(self.player, {"channels": {"matches": {"on": False, "push": True, "email": True}}})
        self.assertIsNone(notify(self.player, K.MATCH, "مباراة"))
        self.assertIsNone(notify(self.player, K.WAITLIST, "انتظار"))
        self.assertIsNotNone(notify(self.player, K.TEAM, "فريق"))

    def test_locked_categories_cannot_be_turned_off(self):
        preferences.save(self.player, {"channels": {"security": {"on": False, "push": False}}})
        self.assertIsNotNone(notify(self.player, K.SECURITY, "أمان"))
        self.assertTrue(preferences.decide(self.player, "security")["push"])

    def test_other_roles_categories_are_ignored_when_saving(self):
        prefs = preferences.save(self.scout, {"channels": {"bookings": {"on": False}, "scouting": {"on": False}}})
        self.assertEqual(set(prefs.channels), {"scouting"})

    @PUSH_ON
    def test_push_channel_and_quiet_hours(self):
        subscribe(self.player)
        with mock.patch("notifications.push._post", return_value=(201, None)) as post:
            with self.captureOnCommitCallbacks(execute=True):
                notify(self.player, K.TEAM, "دعوة")
            self.assertEqual(post.call_count, 1)
            preferences.save(self.player, {"channels": {"teams": {"on": True, "push": False}}})
            with self.captureOnCommitCallbacks(execute=True):
                notify(self.player, K.TEAM, "دعوة ثانية")
            self.assertEqual(post.call_count, 1)  # in the app only
            now = timezone.localtime()
            preferences.save(self.player, {"quiet_start": (now - timedelta(hours=1)).time(), "quiet_end": (now + timedelta(hours=1)).time()})
            with self.captureOnCommitCallbacks(execute=True):
                notify(self.player, K.MATCH, "مباراة")
                notify(self.player, K.SECURITY, "أمان")
            self.assertEqual(post.call_count, 2)  # quiet: only the security one went out
        self.assertEqual(Notification.objects.filter(user=self.player).count(), 4)

    def test_quiet_hours_across_midnight(self):
        prefs = NotificationPreference(quiet_start=time(23), quiet_end=time(7))
        at = lambda h: timezone.make_aware(timezone.datetime(2026, 1, 1, h, 30))  # noqa: E731
        self.assertTrue(preferences.in_quiet_hours(prefs, at(23)))
        self.assertTrue(preferences.in_quiet_hours(prefs, at(3)))
        self.assertFalse(preferences.in_quiet_hours(prefs, at(12)))

    @override_settings(NOTIFY_BY_EMAIL=True)
    def test_email_per_category(self):
        preferences.save(self.player, {"channels": {"matches": {"on": True, "push": True, "email": False}}})
        with self.captureOnCommitCallbacks(execute=True):
            notify(self.player, K.MATCH, "مباراة", email=("مباراة", ["x"], ""))
            notify(self.player, K.TEAM, "فريق", email=("فريق", ["x"], ""))
        self.assertEqual([m.subject for m in mail.outbox], ["تقسيمة | فريق"])

    @override_settings(WEBPUSH_VAPID_PRIVATE_KEY="")
    def test_preferences_page_shows_only_relevant_categories(self):
        self.client.force_login(self.owner)
        page = self.client.get(reverse("notifications:preferences"))
        self.assertContains(page, "ملاعبي")
        self.assertNotContains(page, 'name="matches-on"')
        self.client.force_login(self.player)
        page = self.client.get(reverse("notifications:preferences"))
        self.assertContains(page, 'name="matches-on"')
        self.assertNotContains(page, 'name="stadium-on"')
        self.assertContains(page, "مو مفعّلة في تقسيمة للحين")  # push not configured: said plainly

    def test_preferences_page_saves(self):
        self.client.force_login(self.player)
        self.client.post(reverse("notifications:preferences"), {
            "matches-on": "on", "teams-on": "on", "teams-push": "on", "quiet": "on",
            "quiet_start": "22:30", "quiet_end": "06:00", "remind_hours": "24",
        })
        prefs = NotificationPreference.objects.get(user=self.player)
        self.assertFalse(prefs.channels["matches"]["push"])
        self.assertFalse(prefs.channels["bookings"]["on"])
        self.assertEqual((prefs.quiet_start, prefs.remind_hours, prefs.push_preview), (time(22, 30), 24, False))


class CenterTests(Setup):
    def setUp(self):
        super().setUp()
        self.match_note = notify(self.player, K.MATCH, "مباراة", url="/matches/")
        self.team_note = notify(self.player, K.TEAM, "فريق")
        self.client.force_login(self.player)

    def test_filters(self):
        page = self.client.get(reverse("notifications:center"), {"c": "teams"})
        self.assertContains(page, "فريق")
        self.assertNotContains(page, "<b>مباراة")
        self.client.post(reverse("notifications:read", args=[self.team_note.pk]))
        unread = self.client.get(reverse("notifications:center"), {"s": "unread"})
        self.assertContains(unread, "<b>مباراة")
        self.assertNotContains(unread, "<b>فريق")

    def test_open_marks_read_and_goes_to_page(self):
        response = self.client.post(reverse("notifications:open", args=[self.match_note.pk]))
        self.assertRedirects(response, "/matches/", fetch_redirect_response=False)
        self.match_note.refresh_from_db()
        self.assertTrue(self.match_note.is_read)

    def test_read_all_in_one_category_and_dismiss(self):
        self.client.post(reverse("notifications:read_all"), {"c": "teams"})
        self.assertEqual(list(self.player.notifications.unread().values_list("kind", flat=True)), [K.MATCH])
        self.client.post(reverse("notifications:dismiss", args=[self.match_note.pk]))
        self.assertFalse(Notification.objects.filter(pk=self.match_note.pk).exists())

    def test_someone_elses_notification_is_404(self):
        theirs = notify(self.organizer, K.TEAM, "لغيري")
        for name in ("open", "read", "dismiss"):
            self.assertEqual(self.client.post(reverse(f"notifications:{name}", args=[theirs.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("notifications:center")), "لغيري")

    def test_only_internal_destinations(self):
        self.assertEqual(safe_url("https://evil.example/x"), "")
        self.assertEqual(safe_url("//evil.example/x"), "")
        self.assertEqual(safe_url("javascript:alert(1)"), "")
        self.assertEqual(safe_url("/matches/3/"), "/matches/3/")
        with override_settings(SITE_URL="https://taqseema.test"):
            self.assertEqual(safe_url("https://taqseema.test/me/"), "/me/")
        note = notify(self.player, K.TEAM, "رابط برّا", url="https://evil.example/")
        self.assertEqual(note.url, "")

    def test_pagination_and_owner_layout(self):
        for i in range(25):
            notify(self.player, K.TEAM, f"رقم {i}")
        page = self.client.get(reverse("notifications:center"))
        self.assertEqual(len(page.context["page"].object_list), 20)
        self.assertContains(self.client.get(reverse("notifications:center"), {"page": 2}), "رقم 0")
        notify(self.owner, K.STADIUM, "حجز في ملعبك")
        self.client.force_login(self.owner)
        page = self.client.get(reverse("notifications:center"))
        self.assertContains(page, "حجز في ملعبك")
        self.assertTemplateUsed(page, "owner/base.html")

    def test_old_address_redirects(self):
        self.assertRedirects(self.client.get("/me/notifications/"), reverse("notifications:center"), fetch_redirect_response=False)


@PUSH_ON
class PushTests(Setup):
    def post_json(self, name, body):
        return self.client.post(reverse(f"notifications:{name}"), json.dumps(body), content_type="application/json")

    def test_rfc8291_test_vector(self):
        sender = ec.derive_private_key(int.from_bytes(push.b64d("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
        body = push.encrypt(b"When I grow up, I want to be a watermelon",
                            "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                            "BTBZMqHH6r4Tts7J_aSIgg", salt=push.b64d("DGv6ra1nlYgDCS1FRnbzlw"), sender_key=sender)
        self.assertEqual(push.b64e(body), (
            "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_y"
            "l95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"))

    def test_vapid_header_is_a_valid_es256_jwt(self):
        header = push.vapid_header(GOOGLE)
        token, key = header[len("vapid t="):].split(", k=")
        self.assertEqual(key, PUBLIC)
        head, claims, signature = token.split(".")
        self.assertEqual(json.loads(push.b64d(claims))["aud"], "https://fcm.googleapis.com")
        raw = push.b64d(signature)
        public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.b64d(PUBLIC))
        public.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                      f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))

    def test_configuration_problems(self):
        self.assertEqual(push.config_problem(), "")
        with override_settings(WEBPUSH_VAPID_PRIVATE_KEY=""):
            self.assertIn("not set", push.config_problem())
        with override_settings(WEBPUSH_VAPID_SUBJECT="ops@example.com"):
            self.assertIn("mailto", push.config_problem())
        with override_settings(WEBPUSH_VAPID_PUBLIC_KEY=push.new_vapid_keys()[1]):
            self.assertIn("doesn't match", push.config_problem())

    def test_subscribe_several_devices_and_remove(self):
        self.client.force_login(self.player)
        for endpoint in (APPLE, GOOGLE):
            p256dh, auth = device_keys()
            response = self.post_json("push_subscribe", {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}})
            self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.player.push_subscriptions.count(), 2)
        self.post_json("push_unsubscribe", {"endpoint": APPLE})
        self.assertEqual(list(self.player.push_subscriptions.values_list("endpoint", flat=True)), [GOOGLE])

    def test_rejects_unknown_hosts_and_bad_keys(self):
        self.client.force_login(self.player)
        p256dh, auth = device_keys()
        for endpoint in ("https://127.0.0.1/push", "http://fcm.googleapis.com/x", "https://evil.example/push",
                         "https://fcm.googleapis.com.evil.example/x", "https://user@fcm.googleapis.com/x"):
            self.assertEqual(self.post_json("push_subscribe", {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}).status_code, 400)
        self.assertEqual(self.post_json("push_subscribe", {"endpoint": APPLE, "keys": {"p256dh": "bad", "auth": auth}}).status_code, 400)
        self.assertFalse(PushSubscription.objects.exists())

    def test_needs_login_and_only_removes_own_devices(self):
        p256dh, auth = device_keys()
        self.assertEqual(self.post_json("push_subscribe", {"endpoint": APPLE, "keys": {"p256dh": p256dh, "auth": auth}}).status_code, 302)
        theirs = subscribe(self.organizer)
        self.client.force_login(self.player)
        self.client.post(reverse("notifications:push_unsubscribe"), {"id": theirs.pk})
        self.assertTrue(PushSubscription.objects.filter(pk=theirs.pk).exists())

    @override_settings(WEBPUSH_MAX_DEVICES=2)
    def test_device_limit_keeps_newest(self):
        self.client.force_login(self.player)
        for i in range(3):
            p256dh, auth = device_keys()
            self.post_json("push_subscribe", {"endpoint": f"{GOOGLE}{i}", "keys": {"p256dh": p256dh, "auth": auth}})
        self.assertEqual(self.player.push_subscriptions.count(), 2)

    def test_delivery_results(self):
        device = subscribe(self.player)
        message = {"title": "x"}
        with mock.patch("notifications.push._post", return_value=(201, None)):
            self.assertEqual(push.send(device, message), "sent")
        with mock.patch("notifications.push._post", return_value=(503, None)) as post, mock.patch("notifications.push.time.sleep"):
            self.assertEqual(push.send(device, message), "failed")
            self.assertEqual(post.call_count, 3)  # retried
        device.refresh_from_db()
        self.assertEqual(device.failures, 1)
        with mock.patch("notifications.push._post", return_value=(410, None)):
            self.assertEqual(push.send(device, message), "gone")
        self.assertFalse(PushSubscription.objects.filter(pk=device.pk).exists())

    def test_device_forgotten_after_repeated_failures(self):
        device = subscribe(self.player)
        PushSubscription.objects.filter(pk=device.pk).update(failures=push.GIVE_UP_AFTER - 1)
        device.refresh_from_db()
        with mock.patch("notifications.push._post", return_value=(400, None)):
            self.assertEqual(push.send(device, {"title": "x"}), "gone")

    def test_failed_push_never_breaks_the_booking(self):
        subscribe(self.organizer)
        with mock.patch("notifications.push.send_to_user", side_effect=RuntimeError("down")), \
                self.assertLogs("notifications.push", "ERROR"):
            booking = self.book()
        self.assertTrue(booking.pk)
        self.assertTrue(Notification.objects.filter(user=self.organizer, kind=K.BOOKING).exists())

    def test_nothing_is_pushed_if_the_transaction_rolls_back(self):
        from django.db import transaction

        subscribe(self.player)
        with mock.patch("notifications.push._post", return_value=(201, None)) as post:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                try:
                    with transaction.atomic():
                        notify(self.player, K.TEAM, "ما صار")
                        raise RuntimeError
                except RuntimeError:
                    pass
            self.assertEqual(callbacks, [])
            self.assertEqual(post.call_count, 0)

    def test_payload_is_short_and_private_when_asked(self):
        note = notify(self.player, K.MATCH, "سرّي " * 20, "خاص " * 80, url="/matches/1/", key="m-1")
        full = push.payload_for(note)
        self.assertLessEqual(len(full["title"]), push.TITLE_MAX)
        self.assertLessEqual(len(full["body"]), push.BODY_MAX)
        self.assertLessEqual(len(json.dumps(full, ensure_ascii=False).encode()), push.MAX_PAYLOAD)
        self.assertEqual((full["url"], full["tag"], full["category"]), ("/matches/1/", "m-1", "matches"))
        hidden = push.payload_for(note, preview=False)
        self.assertNotIn("سرّي", hidden["title"] + hidden["body"])
        self.assertNotIn("خاص", hidden["title"] + hidden["body"])
        for value in json.dumps(full, ensure_ascii=False), json.dumps(hidden, ensure_ascii=False):
            self.assertNotIn(self.player.email, value)

    def test_details_reach_the_phone_and_watch(self):
        note = notify(self.player, K.SCOUT, "ماجد عينه عليك 👀", "أكاديمية النخبة", details=[
            ("الكشّاف", "ماجد"), ("الجهة", "أكاديمية النخبة"), ("سبب التواصل", "تجربة أداء"),
            ("الرسالة", "شفتك تلعب.\nنبي نعزمك."), ("طريقة التواصل مع الكشّاف", "majed@academy.sa"), ("ملاحظة", "للصفحة بس"),
        ])
        self.assertEqual(push.payload_for(note)["body"], "\n".join([
            "أكاديمية النخبة",
            "«شفتك تلعب.\nنبي نعزمك.»",
            push.RULE,
            "• السبب: تجربة أداء",
            "• للتواصل: majed@academy.sa",
        ]))
        self.assertNotIn("majed", push.payload_for(note, preview=False)["body"])

    def test_long_details_stay_within_one_push(self):
        note = notify(self.player, K.SCOUT, "طلب", "ملخص", details=[(f"بند {i}", "نص طويل " * 60) for i in range(12)])
        message = push.payload_for(note)
        self.assertTrue(message["body"].startswith("ملخص"))
        self.assertLessEqual(len(message["body"]), push.BODY_MAX)
        push.encrypt(json.dumps(message, ensure_ascii=False).encode(), *device_keys())  # fits one encrypted record

    def test_encrypted_body_decrypts_on_the_device(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        device_key = ec.generate_private_key(ec.SECP256R1())
        p256dh, auth = push.b64e(push._public_bytes(device_key)), push.b64e(os.urandom(16))
        body = push.encrypt(b'{"title":"hi"}', p256dh, auth)
        salt, length = body[:16], body[20]
        sender = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), body[21:21 + length])
        shared = device_key.exchange(ec.ECDH(), sender)
        ikm = push._hkdf(push.b64d(auth), shared, b"WebPush: info\x00" + push.b64d(p256dh) + body[21:21 + length], 32)
        cek = push._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
        nonce = push._hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
        self.assertEqual(AESGCM(cek).decrypt(nonce, body[21 + length:], None), b'{"title":"hi"}\x02')

    def test_test_push_endpoint(self):
        self.client.force_login(self.player)
        subscribe(self.player)
        with mock.patch("notifications.push._post", return_value=(201, None)):
            data = self.post_json("push_test", {}).json()
        self.assertEqual((data["ok"], data["sent"]), (True, 1))

    @override_settings(WEBPUSH_VAPID_PRIVATE_KEY="")
    def test_unconfigured_push_is_refused_plainly(self):
        self.client.force_login(self.player)
        self.assertEqual(self.post_json("push_test", {}).status_code, 503)
        p256dh, auth = device_keys()
        self.assertEqual(self.post_json("push_subscribe", {"endpoint": APPLE, "keys": {"p256dh": p256dh, "auth": auth}}).status_code, 503)


class ReminderTests(Setup):
    def test_match_and_booking_reminders_once_at_chosen_time(self):
        soon = timezone.now() + timedelta(hours=2)
        match = self.open_match()
        Match.objects.filter(pk=match.pk).update(start=soon, end=soon + timedelta(hours=1))
        join_match(Match.objects.get(pk=match.pk), self.player)
        lone = self.book(player=self.player, hour=17)
        type(lone).objects.filter(pk=lone.pk).update(start=soon, end=soon + timedelta(hours=1))
        NotificationPreference.objects.create(user=self.organizer, remind_hours=1)  # wants it closer to the time
        self.assertEqual(routing.send_reminders(), 2)
        self.assertEqual(routing.send_reminders(), 0)  # idempotent
        self.assertTrue(Notification.objects.filter(user=self.player, event="match.reminder").exists())
        self.assertTrue(Notification.objects.filter(user=self.player, event="booking.reminder").exists())
        self.assertFalse(Notification.objects.filter(user=self.organizer, kind=K.REMINDER).exists())

    def test_reminders_off(self):
        NotificationPreference.objects.create(user=self.organizer, remind_hours=0)
        booking = self.book()
        type(booking).objects.filter(pk=booking.pk).update(start=timezone.now() + timedelta(minutes=30))
        self.assertEqual(routing.send_reminders(), 0)

    def test_mvp_results_announced_after_voting(self):
        from matches.services import vote_mvp

        match = self.open_match()
        join_match(match, self.player)
        end = timezone.now() - timedelta(hours=1)
        Match.objects.filter(pk=match.pk).update(start=end - timedelta(hours=1), end=end)
        match.refresh_from_db()
        vote_mvp(match, voter=self.organizer, nominee=self.player)
        with override_settings(MATCH_VOTE_HOURS=0):
            routing.announce_results()
            routing.announce_results()
        self.assertEqual(titles(self.player).count("وحش! أنت نجم المباراة 🏆"), 1)


class TestCommandTests(Setup):
    @override_settings(DEBUG=True)
    def test_each_account_gets_only_its_categories(self):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("send_test_notifications", "owner", "scout", "admin", stdout=out)
        self.assertEqual(set(Notification.objects.filter(user=self.scout).values_list("title", flat=True)),
                         {"تجربة: الكشافين", "تجربة: إعلانات تقسيمة", "تجربة: أمان الحساب"})
        self.assertTrue(Notification.objects.filter(user=self.owner, title="تجربة: ملاعبي").exists())
        self.assertFalse(Notification.objects.filter(user=self.owner, title="تجربة: المباريات").exists())
        self.assertTrue(Notification.objects.filter(user=self.admin, title="تجربة: الإدارة").exists())

    def test_refuses_outside_development(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command("send_test_notifications", "owner")


class AppShellTests(TestCase):
    def test_manifest(self):
        data = json.loads(self.client.get(reverse("manifest")).content)
        self.assertEqual((data["display"], data["start_url"], data["scope"]), ("standalone", "/?source=app", "/"))
        self.assertTrue(any(icon["sizes"] == "512x512" for icon in data["icons"]))

    def test_service_worker_and_offline_page(self):
        worker = self.client.get(reverse("service_worker"))
        self.assertEqual(worker["Content-Type"], "application/javascript")
        self.assertEqual(worker["Service-Worker-Allowed"], "/")
        self.assertContains(worker, "notificationclick")
        self.assertContains(self.client.get(reverse("offline")), "ما فيه اتصال")

    def test_pages_link_the_app(self):
        page = self.client.get("/")
        self.assertContains(page, 'rel="manifest"')
        self.assertContains(page, 'rel="apple-touch-icon"')


class RoleCategoriesTests(TestCase):
    """The notification center and preferences only offer what fits the account."""

    def test_organizer_categories(self):
        from notifications.categories import for_user, relevant

        organizer = make_user("org_cats", User.Role.ORGANIZER)
        self.assertEqual(relevant(organizer), ["tournaments", "market", "professionals", "platform", "security"])
        labels = [c.label for c in for_user(organizer)]
        self.assertIn("بطولاتي", labels)
        self.assertIn("طلباتي من السوق", labels)
        for slug in ("matches", "bookings", "reminders", "teams", "performance", "scouting"):
            self.assertNotIn(slug, relevant(organizer))

    def test_provider_categories(self):
        from notifications.categories import for_user, relevant

        provider = make_user("prov_cats", User.Role.PROVIDER)
        self.assertEqual(relevant(provider), ["market", "professionals", "platform", "security"])
        self.assertIn("طلبات خدماتي", [c.label for c in for_user(provider)])

    def test_players_keep_everything(self):
        from notifications.categories import relevant

        player = make_user("pl_cats")
        for slug in ("matches", "bookings", "reminders", "teams", "performance", "tournaments", "market"):
            self.assertIn(slug, relevant(player))

    def test_pages_show_only_role_categories(self):
        organizer = make_user("org_page", User.Role.ORGANIZER)
        self.client.force_login(organizer)
        page = self.client.get(reverse("notifications:preferences"))
        self.assertContains(page, "بطولاتي")
        self.assertContains(page, "طاقم البطولات")
        for label in ("المباريات", "الحجوزات", "أدائي", "الكشافين", "التذكيرات"):
            self.assertNotContains(page, f">{label}<")
        settings_page = self.client.get(reverse("player:settings"))
        self.assertEqual(settings_page.context["prefs"].fields["notify_email"].label,
                         "وصلني تحديثات بطولاتي وطاقمها والتحديثات المهمة على الإيميل")

    def test_irrelevant_kinds_are_not_delivered(self):
        from notifications.models import Notification
        from notifications.services import notify

        provider = make_user("prov_deliver", User.Role.PROVIDER)
        self.assertIsNone(notify(provider, Notification.Kind.MATCH, "x", "y", "/"))
        self.assertIsNotNone(notify(provider, Notification.Kind.SERVICE, "طلب", "y", "/market/"))
        note = provider.notifications.get()
        self.assertEqual(note.category.label, "طلبات خدماتي")
