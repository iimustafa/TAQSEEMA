"""Demo data for the scout account (development only, called from seed_demo).

Uses the existing demo players: gives them an adult date of birth if they have none, varied privacy choices
(most open to scouts, a few hidden or sharing less), then fills the demo scout's lists, notes and requests.
Activity alerts are produced the real way, by running the alert service on the players' actual upcoming
matches and sessions. Safe to run again: everything is get-or-create.
"""
from datetime import date, timedelta

from django.utils import timezone

from accounts.models import User
from bookings.models import Booking
from matches.models import Match, Participant

from . import alerts, services
from .models import ActivityAlert, PlayerPrivacy, ScoutingNote, ScoutRequest, Watchlist, WatchEntry

# username: (date of birth if missing, privacy choices)
OPEN = dict(discoverable=True, show_stats=True, show_passport=True, accept_contact=True, accept_trials=True)
PLAYERS = {
    "demo_player": (date(1997, 3, 9), {**OPEN, "share_matches": True, "share_sessions": True, "share_venue": True}),
    "demo_c11": (date(1999, 8, 21), {**OPEN, "share_matches": True}),
    "demo_c13": (date(2003, 1, 14), {**OPEN, "share_matches": True, "share_sessions": True, "share_venue": True}),
    "demo_c14": (date(2001, 6, 2), {**OPEN, "share_matches": True, "share_venue": True}),
    "demo_c15": (date(2004, 11, 30), {**OPEN, "share_matches": True, "share_venue": True}),
    "demo_c16": (date(2005, 4, 18), {**OPEN, "share_matches": True, "share_sessions": True, "share_venue": True}),
    "demo_c17": (date(1996, 9, 5), {**OPEN, "share_matches": True}),
    "demo_p20": (date(2002, 2, 27), {**OPEN}),
    "demo_p21": (date(2000, 12, 12), {**OPEN, "share_matches": True, "share_venue": True}),
    "demo_p22": (date(1998, 7, 7), {"discoverable": False}),  # keeps himself hidden
    "demo_p23": (date(2001, 5, 25), {**OPEN, "show_stats": False, "accept_trials": False}),
    "demo_p24": (date(2006, 3, 3), {**OPEN, "share_matches": True, "share_venue": True}),
    "demo_p25": (date(2004, 8, 8), {**OPEN, "share_matches": True}),
    "demo_p26": (date(2003, 10, 1), {**OPEN, "share_matches": True, "share_venue": True}),
    "demo_p27": (date(2005, 1, 20), {**OPEN, "share_matches": True, "share_venue": True}),
}

LISTS = {
    "مهاجمين واعدين": ("هدافين صغار في الرياض", [
        ("demo_c16", "high", "سريع ويجيد التسديد بالقدمين"), ("demo_c15", "medium", "يحتاج يحسّن اللعب بظهره للمرمى"),
        ("demo_p25", "medium", ""), ("demo_p26", "low", "شفته مرة وحدة، أبي أشوفه أكثر"),
    ]),
    "حراس مرمى": ("حراس للفئة تحت ٢٣", [
        ("demo_c17", "high", "ردة فعل ممتازة، خبرة كبيرة"), ("demo_p27", "high", "عمره ٢١ وتقييمه يتحسن"),
    ]),
    "مرشحين للتجربة": ("نرسل لهم دعوة لتجربة الأكاديمية", [
        ("demo_c13", "high", "أعلى تقييم بين لاعبين الوسط"), ("demo_c14", "high", "قائد في الملعب"),
        ("demo_p24", "medium", "صغير وواعد"), ("demo_player", "medium", "أفضل لاعب مرتين"),
    ]),
    "قائمتي": ("", [("demo_c11", "medium", "مدافع منظم"), ("demo_p21", "low", ""), ("demo_p23", "low", "أرقامه مخفية")]),
}

NOTES = [
    ("demo_c13", "تقييم مباراة الخميس", 5, 4, 4, "تمرير دقيق تحت الضغط، يقرأ اللعب بسرعة.",
     "يحتاج يشارك أكثر في الضغط العالي.", "من أفضل لاعبين الوسط اللي شفتهم هالموسم. مرشح قوي للتجربة.", "high"),
    ("demo_c16", "ملاحظات أولية", 4, 3, 5, "سرعة كبيرة وانطلاقات من الطرف.", "التمركز وقت الهجمة المرتدة.",
     "مهاجم سريع يناسب اللعب على المرتدات.", "high"),
    ("demo_c17", "حارس بخبرة", 4, 4, 3, "قوي في الكرات العالية والانفراد.", "توزيع الكرة بالرجل.",
     "حارس جاهز، العمر ممكن يكون عائق للفئات الصغيرة.", "medium"),
    ("demo_p24", "موهبة صغيرة", 4, 3, 3, "مهارة عالية في المراوغة.", "اللياقة في آخر المباراة.",
     "يحتاج متابعة لموسم كامل قبل القرار.", "medium"),
]


def _user(username):
    return User.objects.select_related("profile").filter(username=username).first()


def seed_scout(scout, stdout=None):
    say = stdout.write if stdout else (lambda *_: None)
    profile = services.activate(scout)
    profile.organization = profile.organization or "أكاديمية تقسيمة للمواهب"
    profile.academy = "أكاديمية الشباب"
    profile.city = "الرياض"
    profile.positions = ["fwd", "mid", "gk"]
    profile.age_groups = ["18-21", "22-25"]
    profile.experience = profile.experience or "كشّاف مواهب في الدوري الممتاز للشباب"
    profile.bio = "أدوّر على لاعبين بين ١٨ و٢٥ سنة لأكاديمية الشباب في الرياض."
    profile.save()

    players = {}
    for username, (dob, privacy) in PLAYERS.items():
        user = _user(username)
        if user is None:
            continue
        if not user.profile.date_of_birth:
            user.profile.date_of_birth = dob
            user.profile.save(update_fields=["date_of_birth"])
        PlayerPrivacy.objects.update_or_create(user=user, defaults=privacy)
        players[username] = user
    say(f"scout demo: {len(players)} demo players set up for scouting")

    for name, (description, rows) in LISTS.items():
        wl, _ = Watchlist.objects.get_or_create(scout=scout, name=name, defaults={"description": description})
        for username, priority, note in rows:
            if username in players:
                WatchEntry.objects.get_or_create(watchlist=wl, player=players[username],
                                                 defaults={"priority": priority, "notes": note})

    for username, title, tech, tact, phys, strengths, improve, overall, priority in NOTES:
        if username in players:
            ScoutingNote.objects.get_or_create(scout=scout, player=players[username], title=title, defaults=dict(
                technical=tech, tactical=tact, physical=phys, strengths=strengths, improvements=improve,
                assessment=overall, priority=priority))

    _requests(scout, players)
    sent = _alerts(scout)
    say(f"scout demo: lists, notes and requests ready; {sent} activity alert(s) from real upcoming activities")


def _requests(scout, players):
    if ScoutRequest.objects.filter(scout=scout).exists():
        return
    contact = "majed.scout@taqseema.test"
    plan = [
        ("demo_c13", ScoutRequest.Kind.TRIAL, dict(trial_type="academy", title="تجربة أداء أكاديمية الشباب",
                                                   proposed_at=timezone.now() + timedelta(days=9), venue="ملعب الأكاديمية، الرياض",
                                                   message="شفت مستواك في مبارياتك الأخيرة ونبيك تجرب معنا.",
                                                   instructions="جيب حذاء عشب صناعي ولبس رياضي."), True),
        ("demo_c16", ScoutRequest.Kind.TRIAL, dict(trial_type="club", title="تجربة فريق تحت ٢١",
                                                   proposed_at=timezone.now() + timedelta(days=6), venue="ملعب النادي",
                                                   message="سرعتك لفتت انتباهي، ودنا نشوفك في حصة تدريبية."), None),
        ("demo_p24", ScoutRequest.Kind.CONTACT, dict(reason="متابعة مستوى", message="هلا زياد، ودي أتواصل معك بخصوص برنامج الأكاديمية للمواهب."), None),
        ("demo_c15", ScoutRequest.Kind.CONTACT, dict(reason="فرصة تدريب", message="عندنا حصص تدريب مسائية للمهاجمين، تحب تنضم؟"), False),
    ]
    for username, kind, fields, answer in plan:
        player = players.get(username)
        if player is None:
            continue
        try:
            request = services.send_request(scout, player, kind, scout_contact=contact, **fields)
        except services.ScoutError:
            continue
        if answer is not None:
            services.respond(player, request, answer)


def _alerts(scout):
    """Run the real alert service on watched players' upcoming activities (it skips what they don't share)."""
    now = timezone.now()
    sent = 0
    watched = User.objects.filter(pk__in=WatchEntry.objects.filter(watchlist__scout=scout, notify=True).values("player_id"))
    for player in watched:
        for entry in (Participant.objects.filter(player=player, status=Participant.Status.JOINED, match__status=Match.Status.OPEN,
                                                 match__start__gt=now).select_related("match__stadium").order_by("match__start")[:2]):
            sent += alerts.activity_started(ActivityAlert.Kind.MATCH, entry.match, player)
        for booking in (Booking.objects.confirmed().filter(player=player, start__gt=now, match__isnull=True)
                        .select_related("stadium").order_by("start")[:1]):
            sent += alerts.activity_started(ActivityAlert.Kind.SESSION, booking, player)
    return sent
