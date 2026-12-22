from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.models import Profile, User

DEMO_PASSWORD = "taqseema-demo-2026"

DEMO_USERS = [
    {
        "username": "demo_player",
        "phone": "+966500000001",
        "first_name": "فيصل",
        "last_name": "العتيبي",
        "role": User.Role.PLAYER,
        "profile": {
            "city": "الرياض",
            "position": Profile.Position.MIDFIELDER,
            "preferred_foot": Profile.Foot.RIGHT,
            "skill_level": 4,
            "bio": "لاعب وسط، أحب التمريرات الطويلة. ألعب خماسي كل خميس.",
        },
    },
    {"username": "demo_owner", "phone": "+966500000002", "first_name": "خالد", "last_name": "الحربي", "role": User.Role.STADIUM_OWNER, "profile": {"city": "جدة"}},
    {"username": "demo_organizer", "phone": "+966500000003", "first_name": "محمد", "last_name": "القحطاني", "role": User.Role.ORGANIZER, "profile": {"city": "الدمام"}},
    {"username": "demo_scout", "phone": "+966500000090", "first_name": "ماجد", "last_name": "الشهري", "role": User.Role.SCOUT, "profile": {"city": "الرياض"}},
]


class Command(BaseCommand):
    help = "Create demo accounts (development only). Password: " + DEMO_PASSWORD

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo only runs with DEBUG=True.")
        for data in DEMO_USERS:
            profile_data = data.pop("profile", {})
            user, created = User.objects.get_or_create(
                username=data["username"], defaults={**data, "email": f"{data['username']}@taqseema.test"}
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            Profile.objects.filter(user=user).update(**profile_data)
            if not user.phone:
                user.phone = data["phone"]
                user.save(update_fields=["phone"])
            self.stdout.write(f"{'created' if created else 'exists '}  {user.phone}  ({user.get_role_display()})")
        from stadiums.demo import seed_stadiums

        owner = User.objects.get(username="demo_owner")
        player = User.objects.get(username="demo_player")
        seed_stadiums(owner=owner, player=player, stdout=self.stdout)

        from player.demo import seed_player_area

        seed_player_area(player=player, organizer=User.objects.get(username="demo_organizer"), owner=owner, stdout=self.stdout)

        from scouting.demo import seed_scout

        seed_scout(User.objects.get(username="demo_scout"), stdout=self.stdout)

        from player.league_demo import seed_league

        seed_league(stdout=self.stdout)
        self.stdout.write(self.style.SUCCESS(f"Demo password: {DEMO_PASSWORD}"))
