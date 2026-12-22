"""One place to tell a user something: an in-app notification, then push, email and SMS.

Every notification in Taqseema goes through ``notify``. It applies, in order: the category must be relevant
to the account (categories.relevant), the user's preferences for that category, idempotency (``key``), and
a safe destination URL. Push, email and SMS go out after the surrounding transaction commits, and never
raise, so a failed delivery can't undo a booking or a match join.
"""
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from . import preferences, push
from .categories import of_kind
from .models import Notification
from .sms import send_sms

log = logging.getLogger(__name__)


def after_commit(func):
    """Run ``func`` (which sends notifications) once the surrounding transaction commits, or now if there is none.

    A failure is logged, never raised: the team or tournament change it reports has already been saved.
    """
    def run():
        try:
            func()
        except Exception:  # noqa: BLE001 - a notification must never undo or break the action it reports
            log.exception("notification after commit failed")

    transaction.on_commit(run)


def absolute(url):
    if not url or url.startswith("http"):
        return url
    return settings.SITE_URL.rstrip("/") + url


def send_email(user, subject, lines, url="", action="", *, always=False):
    """A short Arabic RTL email with a plain-text twin. ``lines`` are paragraphs; ``url`` is the button link.

    Skipped while NOTIFY_BY_EMAIL is off, unless ``always`` (account security emails such as password reset).
    """
    if not user or not user.email:
        return False
    if not (always or settings.NOTIFY_BY_EMAIL):
        return False
    context = {
        "name": user.first_name or user.username, "subject": subject, "lines": lines,
        "url": absolute(url), "action": action or "افتح تقسيمة", "site_url": settings.SITE_URL,
    }
    text = render_to_string("emails/message.txt", context)
    html = render_to_string("emails/message.html", context)
    message = EmailMultiAlternatives(f"تقسيمة | {subject}", text, settings.DEFAULT_FROM_EMAIL, [user.email])
    message.attach_alternative(html, "text/html")
    try:
        message.send()
        return True
    except Exception:
        log.exception("Email to %s failed", user.email)
        return False


def wants(user, channel):
    """The user's current choice for email or SMS, read fresh: it may have changed since ``user`` was loaded."""
    from accounts.models import Profile

    field = {"email": "notify_email", "sms": "notify_sms"}[channel]
    value = Profile.objects.filter(user_id=user.pk).values_list(field, flat=True).first()
    return value is None or value


def safe_url(url):
    """Only addresses inside Taqseema: a path like /matches/3/, or a full link to SITE_URL."""
    if not url:
        return ""
    url = str(url).strip()
    site = settings.SITE_URL.rstrip("/")
    if url.startswith(site + "/"):
        url = url[len(site):]
    if not url.startswith("/") or url.startswith("//") or "\\" in url:
        return ""
    return url if url_has_allowed_host_and_scheme(url, allowed_hosts=None) else ""


def _details(rows):
    """[(label, value), ...] → what the notification center shows under "التفاصيل". Empty values are left out."""
    clean = []
    for label, value in rows or ():
        value = str(value or "").strip()
        if value:
            clean.append([str(label)[:40], value[:1500]])
    return clean[:12]


def notify(user, kind, title, body="", url="", *, key="", email=None, sms=None, event="", data=None, details=None):
    """Create an in-app notification for ``user`` and deliver it where they want it.

    email: (subject, [lines], action label) to also send an email, if the user wants emails for this category.
    sms:   text to also send by SMS, if the user wants SMS and has a phone number.
    details: [(label, value), ...] shown in full in the notification center (the push stays short).
    A non-empty ``key`` makes the call idempotent: the same key for the same user is sent once.
    Returns the notification, or None when it was already sent or the user doesn't receive this category.
    """
    if not user or not getattr(user, "is_active", True):
        return None
    choice = preferences.decide(user, of_kind(kind).slug)
    if not choice["on"]:
        return None
    url = safe_url(url)
    data = dict(data or {})
    if details:
        data["details"] = _details(details)
    try:
        with transaction.atomic():
            note = Notification.objects.create(
                user=user, kind=kind, title=title[:140], body=body[:400], url=url, key=key[:80],
                event=event[:40], data=data,
            )
    except IntegrityError:
        return None

    def deliver():
        if choice["push"]:
            push.deliver(note, preview=choice["preview"])
        if email and choice["email"] and wants(user, "email"):
            subject, lines, action = (list(email) + [""])[:3]
            send_email(user, subject, lines, url, action)
        if sms and user.phone and wants(user, "sms"):
            send_sms(user.phone, f"تقسيمة: {sms}")

    transaction.on_commit(deliver)
    return note


def notify_many(users, kind, title, body="", url="", *, exclude=(), key="", **options):
    """The same notification for several users, once each (a user reached through two roles gets one)."""
    seen = {getattr(u, "pk", u) for u in exclude}
    sent = []
    for user in users:
        if user is None or user.pk in seen:
            continue
        seen.add(user.pk)
        note = notify(user, kind, title, body, url, key=key, **options)
        if note:
            sent.append(note)
    return sent


def mark_read(user, pk=None, kinds=None):
    qs = Notification.objects.filter(user=user).unread()
    if pk is not None:
        qs = qs.filter(pk=pk)
    if kinds:
        qs = qs.filter(kind__in=kinds)
    return qs.update(read_at=timezone.now())
