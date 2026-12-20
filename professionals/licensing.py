"""Referee certificates: one per field (centre, assistant, fourth official, VAR), issued the moment the test is passed.

- The referee picks a field when they register (or any time after) and that field's test comes up.
- Passing a field's test issues its certificate straight away: numbered, signed, no wait for staff.
- An attempt with open answers waits "under review" until staff finish grading it; then the same rule applies.
- Failing leaves the field open to retake. Staff can revoke a certificate, and issue it again, from the admin.
"""
import secrets

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from notifications.models import Notification
from notifications.services import notify

from .models import Kind, ProfessionalProfile, RefereeAttempt, RefereeLicense, RefereeTest

FINISHED = (RefereeAttempt.Status.COMPLETED, RefereeAttempt.Status.NEEDS_REVIEW, RefereeAttempt.Status.EXPIRED)
S = RefereeLicense.Status


class LicenseError(Exception):
    pass


def fields():
    """The tests a referee can be certified in: published and tied to a referee role."""
    return RefereeTest.objects.filter(is_active=True, role__isnull=False).select_related("role", "law_version").order_by("order", "pk")


def _referee(user_id):
    return ProfessionalProfile.objects.filter(user_id=user_id, kind=Kind.REFEREE).first()


def apply(profile, test):
    """The referee wants a certificate in this field. Returns that field's record (existing ones are kept)."""
    if profile.kind != Kind.REFEREE:
        raise LicenseError("الشهادات للحكام بس.")
    license, _ = RefereeLicense.objects.get_or_create(profile=profile, test=test)
    return license


def for_user(user):
    """All of the referee's fields, certificates first."""
    rows = RefereeLicense.objects.filter(profile__user=user, profile__kind=Kind.REFEREE).select_related(
        "test__law_version", "test__role", "attempt", "profile")
    order = {S.APPROVED: 0, S.REVIEW: 1, S.TEST: 2, S.REJECTED: 3}
    return sorted(rows, key=lambda r: (order.get(r.status, 9), r.test.order, r.test_id))


def attach(attempt):
    """A test was finished (or its review was): issue the certificate if it passed, otherwise record the result."""
    if attempt.status not in FINISHED or not attempt.test.role_id:
        return None
    profile = _referee(attempt.user_id)
    if profile is None:
        return None  # no referee profile yet: sync() picks the pass up once they register
    license, _ = RefereeLicense.objects.get_or_create(profile=profile, test=attempt.test)
    if license.status in (S.APPROVED, S.REJECTED):
        return license  # already issued, or revoked by staff (only staff can issue it again)
    if attempt.passed:
        return issue(license, attempt)
    if license.status == S.REVIEW and license.attempt_id and license.attempt_id != attempt.pk and attempt.passed is None:
        return license
    license.attempt = attempt
    license.status = S.REVIEW if attempt.status == RefereeAttempt.Status.NEEDS_REVIEW else S.TEST
    license.save(update_fields=["attempt", "status", "updated_at"])
    return license


def sync(profile):
    """Issue certificates for fields the referee already passed (e.g. before they registered as a referee)."""
    if profile.kind != Kind.REFEREE:
        return []
    issued = []
    passed = (RefereeAttempt.objects.filter(user_id=profile.user_id, passed=True, test__role__isnull=False)
              .select_related("test").order_by("completed_at"))
    for attempt in passed:
        license = RefereeLicense.objects.filter(profile=profile, test=attempt.test).first()
        if license and license.status in (S.APPROVED, S.REJECTED):
            continue
        issued.append(issue(license or RefereeLicense.objects.create(profile=profile, test=attempt.test), attempt))
    return issued


def _number(now):
    for _ in range(8):
        code = f"TQ-REF-{now:%Y}-{secrets.randbelow(900000) + 100000}"
        if not RefereeLicense.objects.filter(number=code).exists():
            return code
    raise LicenseError("ما قدرنا نولّد رقم شهادة. جرّب مرة ثانية.")


def issue(license, attempt=None, by=None):
    """Issue (or re-issue) the certificate. Needs a passed attempt of this field's test."""
    attempt = attempt or license.attempt
    if not (attempt and attempt.passed and attempt.test_id == license.test_id):
        raise LicenseError("الشهادة تصدر لاختبار مجتاز بس.")
    now = timezone.now()
    with transaction.atomic():
        license.attempt, license.status, license.decided_by, license.decided_at = attempt, S.APPROVED, by, now
        license.issued_at = license.issued_at if license.number else now
        if by is None:
            license.note = ""
        for _ in range(3):
            license.number = license.number or _number(now)
            try:
                with transaction.atomic():
                    license.save()
                break
            except IntegrityError:
                license.number = None
        else:
            raise LicenseError("ما قدرنا نولّد رقم شهادة. جرّب مرة ثانية.")
        if license.test.role_id:
            license.profile.specialties.add(license.test.role_id)
    notify(license.profile.user, Notification.Kind.PRO, "مبروك! شهادتك جاهزة 🏅",
           f"اجتزت اختبار {license.test.role or license.test}، وصدرت شهادتك باسمك.", license.get_certificate_url(),
           key=f"ref-license-{license.pk}-issued-{license.number}", event="pro.license_approved")
    return license


def revoke(license, by, note=""):
    if license.status != S.APPROVED:
        raise LicenseError("ما فيه شهادة صادرة عشان تنسحب.")
    license.status, license.decided_by, license.decided_at = S.REJECTED, by, timezone.now()
    license.note = (note or "سحبت الإدارة الشهادة. تواصل معها لو عندك استفسار.")[:300]
    license.save(update_fields=["status", "decided_by", "decided_at", "note", "updated_at"])
    notify(license.profile.user, Notification.Kind.PRO, "انسحبت شهادة التحكيم", license.note, reverse("professionals:license"),
           key=f"ref-license-{license.pk}-revoked-{int(license.decided_at.timestamp())}", event="pro.license_rejected")
    return license


def certificate_visible(user, license):
    from . import policy

    if license.status != S.APPROVED:
        return False
    if user.is_authenticated and (user.pk == license.profile.user_id or user.is_staff):
        return True
    return policy.is_public(license.profile)
