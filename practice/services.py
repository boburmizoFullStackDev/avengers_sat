"""Practice checking (sat_makon TECHNICAL.md §6.5), sessions, notes and per-skill accuracy.

Only questions of practice banks and homework sets can be checked here, so this endpoint can never
reveal the answers of a mock test.
"""
import random

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from attempts.services import public_question
from exams.grading import clean_answer, is_correct, key_dict, key_text
from exams.models import Question, Test

from .models import HISTORY_LIMIT, NOTE_LIMIT, SESSION_LIMIT, PracticeAttempt, PracticeSession, VocabNote

PRACTICE_KINDS = ('practice_bank', 'homework')


def practice_questions():
    """Questions that may be practised: in an active practice bank or homework set, and still in a module."""
    return Question.objects.filter(test__kind__in=PRACTICE_KINDS, test__is_active=True, module__isnull=False)


def bank_questions(subject, skill='', difficulty=''):
    qs = practice_questions().filter(test__kind='practice_bank', subject=subject)
    if skill:
        qs = qs.filter(skill=skill)
    if difficulty:
        qs = qs.filter(difficulty=difficulty)
    return qs.order_by('test__order', 'module__order', 'order')


def bank_skills(subject):
    """[(skill, count)] in the bank for one subject."""
    return list(practice_questions().filter(test__kind='practice_bank', subject=subject).exclude(skill='')
                .values_list('skill').annotate(n=Count('id')).order_by('skill'))


def pick_questions(user, subject, skill='', difficulty='', count=10, only_new=False, seed=None):
    qs = bank_questions(subject, skill, difficulty)
    if only_new:
        qs = qs.exclude(practice_attempts__user=user)
    ids = list(qs.values_list('qid', flat=True))
    if count and len(ids) > count:
        ids = sorted(random.Random(seed).sample(ids, count), key=ids.index)
    return ids


def bundle(qids):
    """Public questions for a session, in the given order (unknown or non-practice ids are dropped)."""
    found = {q.qid: q for q in practice_questions().filter(qid__in=qids)}
    return [public_question(found[q]) | {'subject': found[q].subject} for q in qids if q in found]


def _reveal_payload(question):
    k = question.key
    return {
        'key': key_text(key_dict(k, question.type)),
        'answer': k.answer if question.type == 'mc' else None,
        'solution': k.solution,
        'why': k.why or {},
        'mistakes': k.mistakes or [],
        'desmos_steps': k.desmos_steps or [],
    }


@transaction.atomic
def check(user, qid, answer=None, reveal=False, seconds=None):
    """Check one practice answer. A wrong answer gets only {"correct": false}; a right one or a reveal
    also gets the answer and the solution. Returns (payload, error)."""
    question = practice_questions().select_related('key').filter(qid=qid).first()
    if question is None or not hasattr(question, 'key'):
        return None, 'Unknown practice question.'
    attempt, _ = PracticeAttempt.objects.select_for_update().get_or_create(user=user, question=question)
    try:
        seconds = max(0, min(int(seconds or 0), 6 * 3600))
    except (TypeError, ValueError):
        seconds = 0
    now = timezone.now().isoformat()
    if reveal:
        if attempt.tries == 0 and not attempt.revealed:
            attempt.correct = False
        attempt.revealed = True
        attempt.history = (attempt.history + [{'answer': '', 'ok': False, 'revealed': True, 'seconds': seconds, 'at': now}])[-HISTORY_LIMIT:]
        attempt.save()
        return {'correct': False, 'revealed': True, **_reveal_payload(question), 'history': attempt.history}, None

    given = clean_answer(answer)
    if not given:
        return None, 'Enter an answer first.'
    ok = is_correct(key_dict(question.key, question.type), given)
    if attempt.tries == 0 and not attempt.revealed:
        attempt.correct = ok
    attempt.tries += 1
    attempt.given = given
    attempt.solved = attempt.solved or ok
    attempt.history = (attempt.history + [{'answer': given, 'ok': ok, 'seconds': seconds, 'at': now}])[-HISTORY_LIMIT:]
    attempt.save()
    payload = {'correct': ok, 'history': attempt.history}
    if ok:
        payload.update(_reveal_payload(question))
    return payload, None


def solution(user, qid):
    """The answer and solution again, only for a question the student already solved or revealed."""
    attempt = PracticeAttempt.objects.filter(user=user, question__qid=qid).select_related('question__key').first()
    if attempt is None or not (attempt.solved or attempt.revealed) or attempt.question.test.kind not in PRACTICE_KINDS:
        return None, 'Solve the question first.'
    return {'correct': attempt.solved, 'revealed': attempt.revealed, **_reveal_payload(attempt.question),
            'history': attempt.history}, None


def history(user, qids):
    return {a.question.qid: a.history for a in PracticeAttempt.objects.filter(user=user, question__qid__in=qids).select_related('question')}


def skill_accuracy(user, subject=None):
    """[{skill, subject, n, first_try, pct}] from PracticeAttempt (right on the first try)."""
    qs = PracticeAttempt.objects.filter(user=user).filter(Q(tries__gt=0) | Q(revealed=True))
    if subject:
        qs = qs.filter(question__subject=subject)
    rows = (qs.values('question__skill', 'question__subject')
            .annotate(n=Count('id'), first_try=Count('id', filter=Q(correct=True))).order_by('question__subject', 'question__skill'))
    return [{'skill': r['question__skill'] or 'Other', 'subject': r['question__subject'], 'n': r['n'],
             'first_try': r['first_try'], 'pct': round(100 * r['first_try'] / r['n']) if r['n'] else 0} for r in rows]


# ---------- sessions ----------

def _clean_session(data):
    ids = [str(q)[:60] for q in (data.get('ids') or []) if isinstance(q, str)][:200]
    known = set(practice_questions().filter(qid__in=ids).values_list('qid', flat=True))
    ids = [q for q in ids if q in known]
    state = {}
    for qid, v in (data.get('st') or {}).items() if isinstance(data.get('st'), dict) else []:
        if qid in known and isinstance(v, dict):
            state[qid] = {'w': [clean_answer(x) for x in (v.get('w') or [])][:20], 's': bool(v.get('s')),
                          'r': bool(v.get('r')), 'a': clean_answer(v.get('a'))}
    marked = {q: True for q, v in (data.get('marked') or {}).items() if q in known and v} if isinstance(data.get('marked'), dict) else {}
    try:
        index = max(0, min(int(data.get('i') or 0), max(len(ids) - 1, 0)))
    except (TypeError, ValueError):
        index = 0
    subject = data.get('subject') if data.get('subject') in ('math', 'english') else 'math'
    homework = str(data.get('homework') or '')[:80]
    if homework and not Test.objects.filter(slug=homework, kind='homework').exists():
        homework = ''
    return {'question_ids': ids, 'state': state, 'marked': marked, 'index': index, 'subject': subject,
            'title': str(data.get('title') or 'Practice session')[:200], 'homework': homework}


def save_session(user, data, session_id=None):
    """Create or update a saved session. Returns (session, error)."""
    fields = _clean_session(data)
    if not fields['question_ids']:
        return None, 'This session has no questions.'
    if session_id:
        session = PracticeSession.objects.filter(user=user, pk=session_id).first()
        if session is None:
            return None, 'Session not found.'
        for k, v in fields.items():
            setattr(session, k, v)
        session.save()
        return session, None
    if PracticeSession.objects.filter(user=user).count() >= SESSION_LIMIT:
        return None, f'You can keep up to {SESSION_LIMIT} sessions. Delete an old one in Results first.'
    return PracticeSession.objects.create(user=user, **fields), None


# ---------- notes ----------

def add_note(user, word, meaning='', qid=None, context=''):
    word = (word or '').strip()[:100]
    if not word:
        return None, 'Write the word first.'
    if VocabNote.objects.filter(user=user).count() >= NOTE_LIMIT:
        return None, f'You can keep up to {NOTE_LIMIT} notes. Delete some first.'
    question = Question.objects.filter(qid=qid).first() if qid else None
    note = VocabNote.objects.create(user=user, word=word, meaning=(meaning or '').strip()[:500], question=question,
                                    context=(context or '').strip()[:1000])
    return note, None
