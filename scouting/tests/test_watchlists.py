from django.urls import reverse

from scouting import services
from scouting.models import ScoutingNote, Watchlist, WatchEntry

from .helpers import ScoutCase, make_player, make_scout, open_all


class WatchlistTests(ScoutCase):
    def test_create_rename_delete(self):
        wl = services.create_list(self.scout, "مهاجمين")
        with self.assertRaises(services.ScoutError):
            services.create_list(self.scout, "مهاجمين")
        services.rename_list(self.scout, wl, "مهاجمين واعدين")
        self.assertEqual(Watchlist.objects.get(pk=wl.pk).name, "مهاجمين واعدين")
        services.delete_list(self.scout, wl)
        self.assertFalse(Watchlist.objects.filter(pk=wl.pk).exists())

    def test_add_remove_and_no_duplicates(self):
        entry = services.add_player(self.scout, self.watchlist, self.player)
        with self.assertRaises(services.ScoutError):
            services.add_player(self.scout, self.watchlist, self.player)
        other = services.create_list(self.scout, "مرشحين للتجربة")
        services.add_player(self.scout, other, self.player)  # same player, another list: fine
        self.assertEqual(WatchEntry.objects.filter(player=self.player).count(), 2)
        services.remove_entry(self.scout, entry)
        self.assertEqual(WatchEntry.objects.filter(player=self.player).count(), 1)

    def test_move_and_update(self):
        entry = services.add_player(self.scout, self.watchlist, self.player)
        target = services.create_list(self.scout, "حراس")
        services.move_entry(self.scout, entry, target)
        entry.refresh_from_db()
        self.assertEqual(entry.watchlist, target)
        services.update_entry(self.scout, entry, priority="high", notes="سريع", notify_on=False)
        entry.refresh_from_db()
        self.assertEqual((entry.priority, entry.notes, entry.notify), ("high", "سريع", False))

    def test_hidden_player_cannot_be_added(self):
        hidden = make_player("hid2")
        with self.assertRaises(services.ScoutError):
            services.add_player(self.scout, self.watchlist, hidden)

    def test_other_scout_cannot_touch_my_lists(self):
        entry = services.add_player(self.scout, self.watchlist, self.player)
        other = make_scout("other", verified=True)
        with self.assertRaises(services.ScoutError):
            services.add_player(other, self.watchlist, self.player)
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("scouting:list", args=[self.watchlist.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("scouting:entry", args=[entry.pk]), {"action": "remove"}).status_code, 404)
        self.assertTrue(WatchEntry.objects.filter(pk=entry.pk).exists())

    def test_search_and_sort_in_list(self):
        p2 = make_player("p2", first_name="زياد")
        open_all(p2)
        services.add_player(self.scout, self.watchlist, self.player)
        services.add_player(self.scout, self.watchlist, p2, priority="high")
        self.client.force_login(self.scout)
        url = reverse("scouting:list", args=[self.watchlist.pk])
        rows = self.client.get(url + "?sort=priority").context["rows"]
        self.assertEqual(rows[0]["entry"].player, p2)
        self.assertEqual(len(self.client.get(url + "?q=أحمد").context["rows"]), 1)

    def test_watch_view(self):
        self.client.force_login(self.scout)
        self.client.post(reverse("scouting:watch", args=["p1"]), {"watchlist": self.watchlist.pk, "priority": "high"})
        self.assertTrue(WatchEntry.objects.filter(watchlist=self.watchlist, player=self.player, priority="high").exists())


class NoteTests(ScoutCase):
    def test_notes_are_private(self):
        self.client.force_login(self.scout)
        self.client.post(reverse("scouting:add_note", args=["p1"]), {"title": "ملاحظة سرية", "technical": "4", "priority": "high"})
        note = ScoutingNote.objects.get()
        self.assertEqual(note.technical, 4)
        other = make_scout("other2", verified=True)
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("scouting:note", args=[note.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("scouting:player", args=["p1"])), "ملاحظة سرية")
        self.assertNotContains(self.client.get(reverse("scouting:notes")), "ملاحظة سرية")

    def test_notes_do_not_touch_public_rating(self):
        from player.stats import summary

        before = summary(self.player)["rating"]
        ScoutingNote.objects.create(scout=self.scout, player=self.player, title="x", technical=5, tactical=5, physical=5)
        self.assertEqual(summary(self.player)["rating"], before)

    def test_edit_and_delete(self):
        note = ScoutingNote.objects.create(scout=self.scout, player=self.player, title="قديم")
        self.client.force_login(self.scout)
        self.client.post(reverse("scouting:note", args=[note.pk]), {"title": "جديد", "priority": "low"})
        note.refresh_from_db()
        self.assertEqual(note.title, "جديد")
        self.client.post(reverse("scouting:note", args=[note.pk]), {"delete": "1"})
        self.assertFalse(ScoutingNote.objects.exists())


class CompareTests(ScoutCase):
    def test_compare_marks_missing_data(self):
        p2 = make_player("p2c", first_name="ماجد")
        open_all(p2, show_stats=False)
        services.add_player(self.scout, self.watchlist, self.player)
        services.add_player(self.scout, self.watchlist, p2)
        self.client.force_login(self.scout)
        response = self.client.get(reverse("scouting:compare") + "?p=p1&p=p2c&p=stranger")
        rows = response.context["rows"]
        self.assertEqual(len(rows), 2)  # only watched players
        self.assertIsNone(rows[0]["rating"])  # no ratings yet: unavailable, not 0
        self.assertFalse(rows[1]["allowed"])
        self.assertContains(response, "غير متوفر")
        self.assertContains(response, "مخفي")

    def test_head_to_head_board(self):
        p2 = make_player("p2h", first_name="ماجد")
        open_all(p2, show_stats=False)
        services.add_player(self.scout, self.watchlist, self.player)
        services.add_player(self.scout, self.watchlist, p2)
        self.client.force_login(self.scout)
        response = self.client.get(reverse("scouting:compare") + "?p=p1&p=p2h")
        board = response.context["board"]
        self.assertEqual([p["username"] for p in board["players"]], ["p1", "p2h"])
        played = next(s for s in board["stats"] if s["key"] == "played")
        self.assertEqual(played["values"], [0, "hidden"])  # hidden stays hidden, never a number
        self.assertEqual(played["leaders"], [])  # 0 leads nothing
        goals = next(s for s in board["stats"] if s["key"] == "goals")
        self.assertEqual(goals["values"], [None, None])  # not recorded in Taqseema
        self.assertFalse(any(p["winner"] for p in board["players"]))
        self.assertContains(response, 'id="h2h-data"')
        # a single player gets the table only, no versus screen
        self.assertIsNone(self.client.get(reverse("scouting:compare") + "?p=p1").context["board"])

    def test_board_leader_and_winner(self):
        from scouting.selectors import compare_board

        def row(user, **numbers):
            base = dict(player=user, position=None, age=25, allowed=True, rating=None, ratings_count=0, played=0,
                        mvp=0, attendance=None, titles=0, goals=None, assists=None)
            return {**base, **numbers}
        p2 = make_player("p2w", first_name="سعد")
        board = compare_board([row(self.player, rating=4.6, played=10, mvp=2), row(p2, rating=4.1, played=12, mvp=0)])
        lead = {s["key"]: s["leaders"] for s in board["stats"]}
        self.assertEqual(lead["rating"], [0])
        self.assertEqual(lead["played"], [1])
        self.assertEqual(lead["mvp"], [0])
        self.assertEqual([p["wins"] for p in board["players"]], [2, 1])
        self.assertEqual([p["winner"] for p in board["players"]], [True, False])
