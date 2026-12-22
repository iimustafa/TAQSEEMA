from django.core.cache import cache
from django.test import TestCase, override_settings

from accounts.models import User

SITE = "https://taqseema.test"


@override_settings(SITE_URL=SITE)
class WalletCase(TestCase):
    def setUp(self):
        cache.clear()
        self.player = User.objects.create_user("w_player", "w_player@test.local", "pw-123456", first_name="سالم", last_name="الحربي")
        self.player.profile.position = "mid"
        self.player.profile.city = "الرياض"
        self.player.profile.save()
        self.other = User.objects.create_user("w_other", "w_other@test.local", "pw-123456", first_name="ناصر")
