"""Web Push: send a notification to a browser or an iPhone Home Screen app.

Standards only, no paid account: the payload is encrypted for the device (RFC 8291, aes128gcm) and the
request is signed with the site's VAPID key (RFC 8292). Apple, Google, Mozilla and Microsoft run the push
services; the browser tells us which one through the subscription endpoint.

Delivery never raises into the caller: a booking or a match join has already been saved when this runs.
"""
import base64
import json
import logging
import os
import struct
import threading
import time
import urllib.error
import urllib.request
from functools import lru_cache
from urllib.parse import urlsplit

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

log = logging.getLogger(__name__)

RECORD_SIZE = 4096
MAX_PAYLOAD = 3000  # one aes128gcm record, with room to spare
GIVE_UP_AFTER = 5  # consecutive failed deliveries before a device is forgotten
# The title fits one line on a lock screen or a watch. The body starts with the one-line summary (what the
# lock screen shows first); the details follow, one per line, and show in full when the notification is
# opened on the iPhone or scrolled on the Apple Watch.
TITLE_MAX, SUMMARY_MAX, BODY_MAX = 60, 140, 900
# How details read in a push: free text is quoted on its own lines, facts become short bullets, and what
# the title already says (or what only makes sense on the page) is left out.
PUSH_QUOTE = {"الرسالة", "التفاصيل", "عن المباراة", "تعليمات إضافية"}
PUSH_SKIP = {"ملاحظة", "الكشّاف", "اللاعب", "الحالة", "الرد", "الحضور"}
PUSH_LABEL = {"طريقة التواصل مع الكشّاف": "للتواصل", "طريقة التواصل اللي كتبتها": "للتواصل",
              "سبب التواصل": "السبب", "الموعد المقترح": "الموعد", "التاريخ المطلوب": "التاريخ"}
RULE = "────────"


class PushError(Exception):
    pass


# ---- encoding ----

def b64e(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64d(text):
    text = (text or "").strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public_bytes(key):
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _hkdf(salt, ikm, info, length):
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload, p256dh, auth, *, salt=None, sender_key=None):
    """The request body for one push message (RFC 8291 section 4, single record)."""
    if len(payload) > MAX_PAYLOAD:
        raise PushError("payload too large")
    ua_public = b64d(p256dh)
    auth_secret = b64d(auth)
    try:
        receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    except ValueError as error:
        raise PushError("invalid subscription key") from error
    if len(auth_secret) != 16:
        raise PushError("invalid subscription secret")
    sender_key = sender_key or ec.generate_private_key(ec.SECP256R1())
    as_public = _public_bytes(sender_key)
    shared = sender_key.exchange(ec.ECDH(), receiver)
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    ciphertext = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", RECORD_SIZE, len(as_public)) + as_public + ciphertext


# ---- VAPID ----

@lru_cache(maxsize=4)
def _vapid_key(private_b64):
    raw = b64d(private_b64)
    if len(raw) != 32:
        raise PushError("VAPID private key must be 32 bytes (base64url)")
    return ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())


def config_problem():
    """Why push can't be sent, or "" when it can. Never includes the key itself."""
    if not (settings.WEBPUSH_VAPID_PUBLIC_KEY and settings.WEBPUSH_VAPID_PRIVATE_KEY):
        return "WEBPUSH_VAPID_PUBLIC_KEY / WEBPUSH_VAPID_PRIVATE_KEY are not set"
    subject = settings.WEBPUSH_VAPID_SUBJECT
    if not (subject.startswith("mailto:") or subject.startswith("https://")):
        return "WEBPUSH_VAPID_SUBJECT must be a mailto: or https:// address"
    try:
        key = _vapid_key(settings.WEBPUSH_VAPID_PRIVATE_KEY)
    except (PushError, ValueError):
        return "WEBPUSH_VAPID_PRIVATE_KEY is not a valid key"
    if b64e(_public_bytes(key)) != settings.WEBPUSH_VAPID_PUBLIC_KEY.strip():
        return "WEBPUSH_VAPID_PUBLIC_KEY doesn't match the private key"
    return ""


def is_configured():
    return not config_problem()


def new_vapid_keys():
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, "big")
    return b64e(private), b64e(_public_bytes(key))


def vapid_header(endpoint, now=None):
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(now or time.time()) + 12 * 3600,
              "sub": settings.WEBPUSH_VAPID_SUBJECT}
    head = b64e(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64e(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{head}.{body}".encode()
    der = _vapid_key(settings.WEBPUSH_VAPID_PRIVATE_KEY).sign(signing_input, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    token = f"{head}.{body}.{b64e(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={token}, k={settings.WEBPUSH_VAPID_PUBLIC_KEY.strip()}"


# ---- subscriptions ----

def endpoint_allowed(endpoint):
    """Only https endpoints of known push services: the server posts to this address, so it must never be
    an arbitrary or internal one."""
    try:
        parts = urlsplit(endpoint)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.username or parts.password or parts.port not in (None, 443):
        return False
    for allowed in settings.WEBPUSH_ALLOWED_HOSTS:
        allowed = allowed.lower()
        if host == allowed.lstrip(".") or (allowed.startswith(".") and host.endswith(allowed)):
            return True
    return False


def valid_keys(p256dh, auth):
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64d(p256dh))
        return len(b64d(auth)) == 16
    except (ValueError, TypeError):
        return False


# ---- payload ----

def _short(text, limit, keep_lines=False):
    if keep_lines:
        lines = [" ".join(line.split()) for line in (text or "").splitlines()]
        text = "\n".join(line for line in lines if line)
    else:
        text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def push_body(note):
    """Summary line, then the quoted message, then the facts as bullets:

        أكاديمية النخبة · كشّاف موثّق
        «شفتك تلعب في خماسي الخميس…»
        ────────
        • السبب: تجربة أداء
        • للتواصل: majed@academy.sa
    """
    summary = _short(note.body, SUMMARY_MAX)
    quotes, facts = [], []
    for label, value in note.details:
        if label in PUSH_SKIP or not value or value in (note.body or "") or value in note.title:
            continue
        if label in PUSH_QUOTE:
            quotes.append(f"«{_short(value, 400, keep_lines=True)}»")
        else:
            facts.append(f"• {PUSH_LABEL.get(label, label)}: {_short(value, 120)}")
    parts = [summary] if summary else []
    parts += quotes
    if facts:
        if parts:
            parts.append(RULE)
        parts += facts
    return _short("\n".join(parts), BODY_MAX, keep_lines=True)


def payload_for(note, preview=True):
    """What the iPhone and the Apple Watch show. With previews off, the lock screen and the watch show only
    that something arrived, and the content stays in Taqseema."""
    category = note.category
    if preview:
        title, body = _short(note.title, TITLE_MAX), push_body(note)
    else:
        title, body = f"تقسيمة · {category.label}", "جاك إشعار جديد، افتح تقسيمة وشوفه."
    message = {
        "title": title, "body": body,
        "url": note.url or "/notifications/",
        "tag": note.key or f"{category.slug}-{note.pk}",
        "category": category.slug,
        "id": note.pk,
        "ts": int(note.created_at.timestamp() * 1000),
    }
    while len(json.dumps(message, ensure_ascii=False).encode()) > MAX_PAYLOAD - 100 and len(message["body"]) > SUMMARY_MAX:
        message["body"] = _short(message["body"], len(message["body"]) - 100, keep_lines=True)
    return message


# ---- sending ----

def _post(subscription, body, *, ttl, urgency, topic):
    headers = {
        "Authorization": vapid_header(subscription.endpoint),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(ttl),
        "Urgency": urgency,
    }
    if topic:
        headers["Topic"] = topic
    request = urllib.request.Request(subscription.endpoint, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=settings.WEBPUSH_TIMEOUT) as response:
            return response.status, None
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Retry-After")
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, None


def send(subscription, message, *, ttl=24 * 3600, urgency="normal", topic="", attempts=3):
    """Deliver one message to one device. Returns "sent", "gone" (device removed) or "failed"."""
    from .models import PushSubscription

    try:
        body = encrypt(json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode(), subscription.p256dh, subscription.auth)
    except PushError as error:
        log.warning("Push to subscription %s not sent: %s", subscription.pk, error)
        PushSubscription.objects.filter(pk=subscription.pk).delete()
        return "gone"
    topic = "".join(ch for ch in topic if ch.isalnum() or ch in "-_")[:32]
    status = 0
    for attempt in range(attempts):
        status, retry_after = _post(subscription, body, ttl=ttl, urgency=urgency, topic=topic)
        if 200 <= status < 300:
            PushSubscription.objects.filter(pk=subscription.pk).update(failures=0, last_success_at=timezone.now())
            return "sent"
        if status in (404, 410):  # the browser dropped the subscription
            PushSubscription.objects.filter(pk=subscription.pk).delete()
            return "gone"
        if status and status not in (429,) and status < 500:
            break  # 400/401/403/413: retrying won't help
        if attempt + 1 < attempts:
            wait = int(retry_after) if (retry_after or "").isdigit() else 0.5 * (attempt + 1)
            time.sleep(min(wait, 3))
    failures = subscription.failures + 1
    if failures >= GIVE_UP_AFTER:
        PushSubscription.objects.filter(pk=subscription.pk).delete()
        log.warning("Push subscription %s removed after %s failed deliveries (last status %s)", subscription.pk, failures, status)
        return "gone"
    PushSubscription.objects.filter(pk=subscription.pk).update(failures=failures)
    log.warning("Push to subscription %s failed with status %s", subscription.pk, status)
    return "failed"


def send_to_user(user_id, message, **options):
    from .models import PushSubscription

    results = {}
    for subscription in PushSubscription.objects.filter(user_id=user_id):
        results[subscription.pk] = send(subscription, message, **options)
    return results


def deliver(note, preview=True):
    """Push an in-app notification to every device of its user. Runs after the transaction commits."""
    if not is_configured():
        return

    def run():
        try:
            urgency = "high" if note.category.slug in ("security", "admin") else "normal"
            send_to_user(note.user_id, payload_for(note, preview), urgency=urgency, topic=note.key or "")
        except Exception:  # noqa: BLE001 — push must never break anything
            log.exception("Push delivery for notification %s failed", note.pk)

    if settings.WEBPUSH_BACKGROUND:
        def threaded():
            close_old_connections()
            try:
                run()
            finally:
                close_old_connections()

        # Not a daemon: a management command waits for its pushes before the process exits.
        threading.Thread(target=threaded, daemon=False).start()
    else:
        run()
