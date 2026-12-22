"""Badge eligibility: a badge is awarded only from a finished assessment that meets its configured score.

Badges are internal Taqseema skill badges. They are never presented as IFAB, federation or broadcasting
qualifications. Nothing in the ordinary user interface can award one; staff can revoke or outdate them in the admin.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from notifications.models import Notification
from notifications.services import notify

from .models import Assessment, BadgeAward, BadgeDefinition, RefereeAnswer, RefereeAttempt

DISCLAIMER = "شارة مهارة داخلية من تقسيمة، مو رخصة أو اعتماد رسمي من الاتحاد أو IFAB."


def _award(user, badge, score, *, law_version=None, assessment=None, attempt=None):
    now = timezone.now()
    if BadgeAward.objects.filter(user=user, badge=badge, status=BadgeAward.Status.ACTIVE).exists():
        return None
    try:
        with transaction.atomic():
            award = BadgeAward.objects.create(
                user=user, badge=badge, score=round(score, 1), law_version=law_version, assessment=assessment, attempt=attempt,
                expires_at=now + timedelta(days=badge.validity_days) if badge.validity_days else None,
            )
    except IntegrityError:  # another process awarded it a moment ago
        return None
    notify(user, Notification.Kind.PRO, f"كفو! أخذت شارة «{badge.name}» {badge.icon}",
           f"بدرجة {award.score:g} من ١٠٠. {DISCLAIMER}", "/pro/me/badges/",
           key=f"badge-{award.pk}", event="pro.badge_awarded",
           details=[("الشارة", badge.name), ("التصنيف", badge.category), ("الدرجة", f"{award.score:g}"),
                    ("إصدار القوانين", law_version or "")])
    return award


def for_commentary(assessment):
    if assessment.status != Assessment.Status.COMPLETED or assessment.overall is None:
        return []
    awarded = []
    for badge in BadgeDefinition.objects.filter(is_active=True, commentary_test=assessment.test):
        if assessment.overall >= badge.pass_score:
            award = _award(assessment.recording.user, badge, assessment.overall, assessment=assessment)
            if award:
                awarded.append(award)
    return awarded


def _topic_score(attempt, topic, minimum):
    answers = [a for a in attempt.answers.select_related("question") if a.question.topic_id == topic.pk
               and a.score is not None and a.verdict != RefereeAnswer.Verdict.AMBIGUOUS]
    if len(answers) < minimum:
        return None
    return sum(a.score for a in answers) / len(answers)


def for_referee(attempt):
    if attempt.status != RefereeAttempt.Status.COMPLETED or attempt.score is None:
        return []
    awarded = []
    for badge in BadgeDefinition.objects.filter(is_active=True, referee_test=attempt.test).select_related("topic"):
        value = _topic_score(attempt, badge.topic, badge.min_questions) if badge.topic else attempt.score
        if value is not None and value >= badge.pass_score:
            award = _award(attempt.user, badge, value, law_version=attempt.law_version, attempt=attempt)
            if award:
                awarded.append(award)
    return awarded


def change_status(award, status, note=""):
    """Staff: outdate, expire or revoke an award. History stays; the player is told."""
    if award.status == status:
        return award
    award.status = status
    award.status_note = note[:200]
    award.save(update_fields=["status", "status_note"])
    notify(award.user, Notification.Kind.PRO, f"تحدّثت حالة شارتك «{award.badge.name}»",
           f"صارت: {award.get_status_display()}." + (f" {note}" if note else ""), "/pro/me/badges/",
           key=f"badge-status-{award.pk}-{status}", event="pro.badge_status")
    return award


def expire_due(now=None):
    now = now or timezone.now()
    due = BadgeAward.objects.filter(status=BadgeAward.Status.ACTIVE, expires_at__lte=now).select_related("badge", "user")
    for award in due:
        change_status(award, BadgeAward.Status.EXPIRED, "انتهت مدة الشارة، أعد الاختبار عشان تجددها.")
    return len(due)
