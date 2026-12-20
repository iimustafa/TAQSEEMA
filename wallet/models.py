"""The player's digital passport card.

A player has at most one WalletPass. Its ``serial`` is the public membership number printed on the card
(random, never the database id). ``card_key`` is the secret part of the home-screen card link.
"""
import secrets

from django.conf import settings
from django.db import models

from . import designs

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # no 0/O, 1/I: easy to read out loud


def new_serial():
    while True:
        serial = "KM-" + "".join(secrets.choice(ALPHABET) for _ in range(8))
        if not WalletPass.objects.filter(serial=serial).exists():
            return serial


def new_token():
    return secrets.token_urlsafe(24)


class WalletPass(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallet_pass")
    serial = models.CharField("رقم العضوية", max_length=20, unique=True, default=new_serial, editable=False)
    # Secret part of the home-screen card link (/wallet/card/<serial>/<card_key>/). Resetting it retires old links.
    card_key = models.CharField(max_length=64, default=new_token, editable=False)
    # The look of the card (see wallet/designs.py). Each design is a different interactive scene.
    design = models.CharField("تصميم البطاقة", max_length=12, default=designs.DEFAULT, choices=designs.CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "بطاقة جواز"
        verbose_name_plural = "بطاقات الجواز"

    def __str__(self):
        return f"{self.serial} · {self.user}"
