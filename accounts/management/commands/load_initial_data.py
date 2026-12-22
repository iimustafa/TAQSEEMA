from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Load initial_data.json only when the database has no users."

    def handle(self, *args, **options):
        if get_user_model().objects.exists():
            self.stdout.write("Data already loaded, skipping.")
            return
        call_command("loaddata", "initial_data.json")
