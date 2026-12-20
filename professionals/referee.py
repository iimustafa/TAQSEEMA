"""Referee academy: drawing questions, grading answers, and deciding the result.

- Multiple choice: the stored, expert-reviewed answer decides. No AI.
- Video decisions: the chosen decision is checked against the expert answer (no AI); the written explanation is
  compared with the expert explanation and key points by a text model that returns structured JSON. A wrong decision
  caps the explanation, so good wording can't rescue a legally wrong call.
- Ambiguous situations, uncertain model verdicts, or no model available: the answer goes to human review and the
  attempt can't earn a badge until staff finish it.
"""
import logging
import random
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from notifications import routing
from notifications.models import Notification
from notifications.services import notify, notify_many

from . import ai, badges
from .models import RefereeAnswer, RefereeAttempt, RefereeQuestion, RefereeTest

log = logging.getLogger(__name__)

DECISION_WEIGHT = 0.6  # of a video answer; the explanation is the rest
WRONG_DECISION_CAP = 30.0
GRACE = timedelta(seconds=60)


class RefereeError(Exception):
    pass


def start(user, test):
    if not test.is_active:
        raise RefereeError("هالاختبار مو متاح.")
    day_ago = timezone.now() - timedelta(days=1)
    if settings.PRO_REFEREE_ATTEMPTS_PER_DAY and RefereeAttempt.objects.filter(user=user, started_at__gte=day_ago).count() >= settings.PRO_REFEREE_ATTEMPTS_PER_DAY:
        raise RefereeError("وصلت حد المحاولات اليوم. ارجع بكرة.")
    pool = list(test.pool())
    if not pool:
        raise RefereeError("بنك الأسئلة لهالاختبار ما فيه أسئلة مراجعة للحين.")
    open_attempt = RefereeAttempt.objects.filter(user=user, test=test, status=RefereeAttempt.Status.IN_PROGRESS).first()
    if open_attempt:
        return open_attempt
    chosen = random.sample(pool, min(test.question_count, len(pool)))
    with transaction.atomic():
        attempt = RefereeAttempt.objects.create(
            user=user, test=test, law_version=test.law_version,
            deadline=timezone.now() + timedelta(minutes=test.time_limit_minutes) if test.time_limit_minutes else None,
        )
        RefereeAnswer.objects.bulk_create([RefereeAnswer(attempt=attempt, question=q, order=i) for i, q in enumerate(chosen)])
    return attempt


def submit(attempt, answers):
    """``answers``: {answer_pk: (choice_pk or None, explanation)} from the form. Grades what it can right away."""
    if attempt.status != RefereeAttempt.Status.IN_PROGRESS:
        raise RefereeError("هالمحاولة انسلّمت من قبل.")
    now = timezone.now()
    late = attempt.deadline and now > attempt.deadline + GRACE
    with transaction.atomic():
        attempt = RefereeAttempt.objects.select_for_update().get(pk=attempt.pk)
        if attempt.status != RefereeAttempt.Status.IN_PROGRESS:
            raise RefereeError("هالمحاولة انسلّمت من قبل.")
        for answer in attempt.answers.select_related("question"):
            choice_pk, explanation = answers.get(answer.pk, (None, ""))
            valid = answer.question.choices.filter(pk=choice_pk).first() if choice_pk else None
            answer.choice = None if late else valid
            answer.explanation = "" if late else (explanation or "").strip()[:1500]
            answer.save(update_fields=["choice", "explanation"])
        attempt.submitted_at = now
        attempt.status = RefereeAttempt.Status.EXPIRED if late else RefereeAttempt.Status.GRADING
        attempt.save(update_fields=["submitted_at", "status"])
    if late:
        _finish(attempt)
        return attempt
    has_written = attempt.answers.filter(question__kind=RefereeQuestion.QuestionKind.VIDEO).exists()
    from . import jobs

    if has_written:
        jobs.later(grade, attempt.pk)
    else:
        grade(attempt.pk)
    attempt.refresh_from_db()
    return attempt


GRADER = """You grade a football referee's written explanation for TAQSEEMA's internal skill academy.
The correct decision and the reference explanation were written and reviewed by a refereeing expert under the stated \
Laws of the Game edition. They are the only authority: do not use your own memory of the Laws, do not add rules, and \
do not change the correct decision.
Judge whether the referee's explanation gives the same legal reasoning as the reference: the right law, the right \
criteria, the right sanction and any exception. Similar wording with wrong reasoning is wrong. If the explanation is \
too short or unclear to judge, say uncertain.
Reply only with JSON: {"score": 0-100, "verdict": "correct" | "partial" | "incorrect" | "uncertain", \
"covered_points": [..], "missing_points": [..], "wrong_reasoning": [..], "summary": "<two sentences in Saudi Arabic>"}"""


def _grade_explanation(answer):
    question = answer.question
    prompt = (
        f"Laws of the Game edition: {answer.attempt.law_version}\nLaw reference: {question.law_reference}\n"
        f"Situation: {question.prompt}\nCorrect decision: {question.correct_choice}\n"
        f"Reference explanation: {question.reference_explanation}\nKey points:\n- " + "\n- ".join(question.points or ["(none)"]) +
        f"\n\nReferee's decision: {answer.choice or '(none)'}\nReferee's explanation: {answer.explanation or '(empty)'}"
    )
    reply = ai.ask_json(GRADER, prompt)
    verdict = reply.get("verdict")
    if verdict not in ("correct", "partial", "incorrect", "uncertain"):
        verdict = "uncertain"
    try:
        value = max(0.0, min(100.0, float(reply.get("score"))))
    except (TypeError, ValueError):
        verdict, value = "uncertain", None
    feedback = {key: [str(x)[:200] for x in (reply.get(key) or [])][:6] for key in ("covered_points", "missing_points", "wrong_reasoning")}
    feedback["summary"] = str(reply.get("summary") or "")[:400]
    return verdict, value, feedback


def grade_answer(answer):
    question = answer.question
    if question.is_ambiguous:
        answer.verdict, answer.needs_review, answer.score, answer.graded_by = RefereeAnswer.Verdict.AMBIGUOUS, True, None, "auto"
        answer.feedback = {"summary": "هالحالة خلافية أو تحتاج زوايا تصوير ثانية، فتراجعها الإدارة بدل التصحيح الآلي."}
        return answer
    correct = question.correct_choice
    answer.decision_correct = bool(answer.choice_id and correct and answer.choice_id == correct.pk)
    if question.kind == RefereeQuestion.QuestionKind.CHOICE:
        answer.score = 100.0 if answer.decision_correct else 0.0
        answer.verdict = RefereeAnswer.Verdict.CORRECT if answer.decision_correct else (
            RefereeAnswer.Verdict.INCORRECT if answer.choice_id else RefereeAnswer.Verdict.UNANSWERED)
        answer.graded_by = "answer_key"
        answer.feedback = {"summary": question.reference_explanation}
        return answer
    if not answer.choice_id and not answer.explanation:
        answer.score, answer.verdict, answer.graded_by = 0.0, RefereeAnswer.Verdict.UNANSWERED, "answer_key"
        return answer
    if not answer.explanation:
        answer.explanation_score = 0.0
        verdict, feedback = "incorrect", {"missing_points": question.points, "summary": "ما كتبت شرح لقرارك."}
    else:
        try:
            verdict, value, feedback = _grade_explanation(answer)
        except ai.ProviderUnavailable as error:
            answer.needs_review, answer.verdict, answer.score, answer.graded_by = True, RefereeAnswer.Verdict.UNCERTAIN, None, "pending"
            answer.feedback = {"summary": f"القرار انصحح، والشرح ينتظر مراجعة: {error}"}
            return answer
        answer.explanation_score = value
    if verdict == "uncertain" or answer.explanation_score is None:
        answer.needs_review, answer.verdict, answer.score = True, RefereeAnswer.Verdict.UNCERTAIN, None
        answer.feedback, answer.graded_by = feedback, ai.llm_name() or "ai"
        return answer
    explanation = answer.explanation_score if answer.decision_correct else min(answer.explanation_score, WRONG_DECISION_CAP)
    answer.explanation_score = explanation
    answer.score = round((100.0 if answer.decision_correct else 0.0) * DECISION_WEIGHT + explanation * (1 - DECISION_WEIGHT), 1)
    if answer.decision_correct and answer.score >= 80:
        answer.verdict = RefereeAnswer.Verdict.CORRECT
    elif answer.decision_correct or answer.score >= 40:
        answer.verdict = RefereeAnswer.Verdict.PARTIAL
    else:
        answer.verdict = RefereeAnswer.Verdict.INCORRECT
    answer.feedback, answer.graded_by = feedback, (ai.llm_name() or "ai") if answer.explanation else "answer_key"
    return answer


def grade(attempt_pk):
    attempt = RefereeAttempt.objects.select_related("test", "user", "law_version").get(pk=attempt_pk)
    if attempt.status != RefereeAttempt.Status.GRADING:
        return attempt
    for answer in attempt.answers.select_related("question", "choice", "attempt__law_version"):
        grade_answer(answer)
        answer.save()
    return _finish(attempt)


def _finish(attempt):
    """Score the attempt from its graded answers, then badges and a notification."""
    answers = list(attempt.answers.all())
    gradable = [a for a in answers if a.verdict != RefereeAnswer.Verdict.AMBIGUOUS]
    scored = [a.score or 0.0 for a in gradable if a.score is not None or a.verdict == RefereeAnswer.Verdict.UNANSWERED]
    attempt.score = round(sum(scored) / len(gradable), 1) if gradable and len(scored) == len(gradable) else (
        round(sum(scored) / len(scored), 1) if scored else None)
    pending = any(a.needs_review and a.verdict != RefereeAnswer.Verdict.AMBIGUOUS for a in answers) or (not gradable)
    if attempt.status == RefereeAttempt.Status.EXPIRED:
        attempt.score, attempt.passed = 0.0, False
    elif pending:
        attempt.status = RefereeAttempt.Status.NEEDS_REVIEW
        attempt.passed = None
    else:
        attempt.status = RefereeAttempt.Status.COMPLETED
        attempt.passed = attempt.score is not None and attempt.score >= attempt.test.pass_score
    attempt.completed_at = timezone.now()
    attempt.save(update_fields=["score", "status", "passed", "completed_at"])
    url = f"/pro/academy/referee/attempts/{attempt.pk}/"
    if attempt.status == RefereeAttempt.Status.COMPLETED:
        notify(attempt.user, Notification.Kind.PRO,
               "كفو! عديت الاختبار ✅" if attempt.passed else "خلصنا تصحيح اختبارك",
               f"{attempt.test}: {attempt.score:g} من ١٠٠ (النجاح {attempt.test.pass_score}).", url,
               key=f"ref-attempt-{attempt.pk}-done", event="pro.assessment_completed")
        badges.for_referee(attempt)
    elif attempt.status == RefereeAttempt.Status.NEEDS_REVIEW:
        notify(attempt.user, Notification.Kind.PRO, "اختبارك عند المراجعة 📝",
               f"{attempt.test}: فيه إجابات تحتاج مراجعة بشرية قبل النتيجة النهائية.", url,
               key=f"ref-attempt-{attempt.pk}-review", event="pro.assessment_review")
        notify_many(routing.admins(), Notification.Kind.ADMIN, "فيه اختبار تحكيم ينتظر مراجعتك",
                    f"{attempt.user} — {attempt.test}.", f"/admin/professionals/refereeattempt/{attempt.pk}/change/",
                    key=f"ref-attempt-{attempt.pk}-admin")
    from . import licensing

    licensing.attach(attempt)
    return attempt


def finish_review(attempt):
    """Staff finished reviewing the open answers in the admin: recompute and award what's due."""
    if attempt.status not in (RefereeAttempt.Status.NEEDS_REVIEW, RefereeAttempt.Status.COMPLETED):
        raise RefereeError("المحاولة مو بانتظار مراجعة.")
    for answer in attempt.answers.select_related("question"):
        if answer.needs_review and answer.verdict == RefereeAnswer.Verdict.AMBIGUOUS:
            continue
        if answer.needs_review and answer.explanation_score is not None:
            correct = 100.0 if answer.decision_correct else 0.0
            if answer.question.kind == RefereeQuestion.QuestionKind.CHOICE:
                answer.score = correct
            else:
                capped = answer.explanation_score if answer.decision_correct else min(answer.explanation_score, WRONG_DECISION_CAP)
                answer.score = round(correct * DECISION_WEIGHT + capped * (1 - DECISION_WEIGHT), 1)
            answer.needs_review, answer.graded_by = False, "staff"
            answer.verdict = answer.verdict if answer.verdict not in ("", RefereeAnswer.Verdict.UNCERTAIN) else (
                RefereeAnswer.Verdict.CORRECT if answer.score >= 80 else RefereeAnswer.Verdict.PARTIAL if answer.score >= 40 else RefereeAnswer.Verdict.INCORRECT)
            answer.save()
    attempt.status = RefereeAttempt.Status.GRADING
    attempt.review = "reviewed" if attempt.review else attempt.review
    attempt.save(update_fields=["status", "review"])
    return _finish(attempt)


def tests_for(user):
    return RefereeTest.objects.filter(is_active=True).select_related("law_version").prefetch_related("topics")
