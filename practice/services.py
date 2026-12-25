"""Practice checking (sat_makon TECHNICAL.md §6.5), sessions, notes and per-skill accuracy.

Only questions of practice banks and homework sets can be checked here, so this endpoint can never
reveal the answers of a mock test.
"""
import random
from collections import Counter
from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from attempts.services import clean_letters, public_question
from exams.grading import clean_answer, is_correct, key_dict, key_text
from exams.models import DIFFICULTY_CHOICES, TOPIC_SEP, Question, Test

from .models import (HISTORY_LIMIT, NOTE_LIMIT, SESSION_LIMIT, PracticeAttempt, PracticeFlag, PracticeSession, QuestionNote,
                     VocabNote)

PRACTICE_KINDS = ('practice_bank', 'homework')
SESSION_QUESTIONS = 200    # most questions in one session
PACE = {'math': 95, 'english': 71}    # seconds per question on the real test (35 min / 22, 32 min / 27)
MAX_TIME = SESSION_QUESTIONS * max(PACE.values())


def practice_questions():
    """Questions that may be practised: in an active practice bank or homework set, and still in a module."""
    return Question.objects.filter(test__kind__in=PRACTICE_KINDS, test__is_active=True, module__isnull=False)


def bank_questions(subject):
    return (practice_questions().filter(test__kind='practice_bank', subject=subject)
            .order_by('test__order', 'module__order', 'order'))


# Choices of the "Solved", "Marked for Review" and "Redo List" menus.
SOLVED_CHOICES = [('', 'All'), ('new', 'Not tried yet'), ('unsolved', 'Not solved yet'), ('solved', 'Solved'),
                  ('first', 'Solved on the first try'), ('missed', 'Missed on the first try')]
MARKED_CHOICES = [('', 'All'), ('yes', 'Marked'), ('no', 'Not marked')]
REDO_CHOICES = [('', 'All'), ('yes', 'In the redo list'), ('no', 'Not in the list')]

UNSORTED = 'Not sorted into a type yet'    # questions that stop above the last level of the topic tree


@dataclass
class Filters:
    """The advanced filter. Empty means "any"."""
    topics: list = field(default_factory=list)      # topic paths: "Algebra", "Algebra > Linear functions"
    difficulties: list = field(default_factory=list)
    solved: str = ''
    marked: str = ''
    redo: str = ''
    in_tests: bool = True                            # False leaves out questions that full practice tests also use

    @classmethod
    def from_query(cls, data):
        def one(name, choices):
            value = data.get(name, '')
            return value if value in dict(choices) else ''

        levels = [d for d, _ in DIFFICULTY_CHOICES]
        picked = [d for d in levels if d in data.getlist('difficulty')]
        return cls(topics=[t for t in data.getlist('topic') if t][:300],
                   difficulties=picked if len(picked) < len(levels) else [],
                   solved=one('solved', SOLVED_CHOICES), marked=one('marked', MARKED_CHOICES),
                   redo=one('redo', REDO_CHOICES), in_tests=data.get('in_tests') != 'exclude')


def question_state(attempt):
    """What the "Solved" menu looks at: new, first, solved (after a miss) or missed (tried, not solved)."""
    if attempt is None or not (attempt.tries or attempt.revealed):
        return 'new'
    if attempt.solved:
        return 'first' if attempt.correct else 'solved'
    return 'missed'


# Menu value -> the states it lets through.
SOLVED_STATES = {'new': {'new'}, 'unsolved': {'new', 'missed'}, 'solved': {'first', 'solved'}, 'first': {'first'},
                 'missed': {'missed', 'solved'}}


def bank_rows(user, subject):
    """One light row per bank question with everything the filter needs, in bank order."""
    attempts = {a.question_id: a for a in PracticeAttempt.objects.filter(user=user, question__subject=subject)
                .defer('history')}
    flags = {f.question_id: f for f in PracticeFlag.objects.filter(user=user, question__subject=subject)}
    rows = []
    for q in bank_questions(subject).only('id', 'qid', 'topic', 'skill', 'difficulty', 'in_tests'):
        flag = flags.get(q.id)
        rows.append({'qid': q.qid, 'path': q.topic_path, 'difficulty': q.difficulty, 'in_tests': q.in_tests,
                     'state': question_state(attempts.get(q.id)), 'marked': bool(flag and flag.marked),
                     'redo': bool(flag and flag.redo)})
    return rows


def _on_topic(path, topics):
    """`topics` are paths; one that ends in UNSORTED means only the questions right at that level."""
    if not topics:
        return True
    prefixes = {TOPIC_SEP.join(path[:i]) for i in range(1, len(path) + 1)}
    return bool(prefixes & topics) or TOPIC_SEP.join([*path, UNSORTED]) in topics


def row_matches(row, filters, topics=None):
    topics = set(filters.topics) if topics is None else topics
    return (_on_topic(row['path'], topics)
            and (not filters.difficulties or row['difficulty'] in filters.difficulties)
            and (filters.in_tests or not row['in_tests'])
            and (not filters.solved or row['state'] in SOLVED_STATES[filters.solved])
            and (not filters.marked or row['marked'] == (filters.marked == 'yes'))
            and (not filters.redo or row['redo'] == (filters.redo == 'yes')))


def topic_tree(rows):
    """Nested nodes {name, path, n, tried, pct, children} for the question bank page."""
    def build(rows, depth, prefix):
        nodes, unsorted = {}, []
        for row in rows:
            if len(row['path']) > depth:
                nodes.setdefault(row['path'][depth], []).append(row)
            else:
                unsorted.append(row)
        out = [node(name, group, depth, prefix) for name, group in nodes.items()]
        if out and unsorted:
            out.append(node(UNSORTED, unsorted, None, prefix) | {'unsorted': True})
        return out

    def node(name, group, depth, prefix):
        path = [*prefix, name]
        tried = sum(r['state'] != 'new' for r in group)
        return {'name': name, 'path': TOPIC_SEP.join(path), 'n': len(group), 'tried': tried,
                'pct': round(100 * tried / len(group)),
                'children': build(group, depth + 1, path) if depth is not None else []}

    return build(rows, 0, [])


def facets(rows):
    """Rows grouped for the live "questions match" count: [[path, difficulty, in_tests, state, marked, redo, n], ...]."""
    groups = Counter()
    for r in rows:
        groups[(TOPIC_SEP.join(r['path']), r['difficulty'], r['in_tests'], r['state'], r['marked'], r['redo'])] += 1
    return [[*key, n] for key, n in groups.items()]


def pick_questions(user, subject, filters=None, count=10, seed=None):
    filters = filters or Filters()
    topics = set(filters.topics)
    ids = [r['qid'] for r in bank_rows(user, subject) if row_matches(r, filters, topics)]
    count = min(count, SESSION_QUESTIONS) if count > 0 else SESSION_QUESTIONS
    if len(ids) > count:
        ids = sorted(random.Random(seed).sample(ids, count), key=ids.index)
    return ids


def bundle(qids):
    """Public questions for a session, in the given order (unknown or non-practice ids are dropped)."""
    found = {q.qid: q for q in practice_questions().filter(qid__in=qids)}
    return [public_question(found[q]) | {'subject': found[q].subject, 'difficulty': found[q].difficulty} for q in qids if q in found]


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
def check(user, qid, answer=None, reveal=False, seconds=None, clean=False):
    """Check one practice answer. A wrong answer gets only {"correct": false}; a right one or a reveal
    also gets the answer and the solution. A miss puts the question on the redo list; a right answer without
    a miss in this session (`clean`) takes it off again. Returns (payload, error)."""
    question = practice_questions().select_related('key').filter(qid=qid).first()
    if question is None or not hasattr(question, 'key'):
        return None, 'Unknown practice question.'
    attempt, _ = PracticeAttempt.objects.select_for_update().get_or_create(user=user, question=question)
    seconds = _seconds(seconds, 6 * 3600)
    now = timezone.now().isoformat()
    if reveal:
        if attempt.tries == 0 and not attempt.revealed:
            attempt.correct = False
        attempt.revealed = True
        attempt.history = (attempt.history + [{'answer': '', 'ok': False, 'revealed': True, 'seconds': seconds, 'at': now}])[-HISTORY_LIMIT:]
        attempt.save()
        set_flag(user, question, redo=True)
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
    if not ok:
        set_flag(user, question, redo=True)
    elif clean:
        set_flag(user, question, redo=False)
    payload = {'correct': ok, 'history': attempt.history}
    if ok:
        payload.update(_reveal_payload(question))
    return payload, None


def set_flag(user, question, **values):
    """Set marked/redo on a question; nothing is stored while both are off."""
    if not any(values.values()):
        PracticeFlag.objects.filter(user=user, question=question).update(**values)
        PracticeFlag.objects.filter(user=user, question=question, marked=False, redo=False).delete()
    else:
        PracticeFlag.objects.update_or_create(user=user, question=question, defaults=values)


def flag_question(user, qid, data):
    """{"marked": bool} and/or {"redo": bool} from the session page. Returns (flags, error)."""
    question = practice_questions().filter(qid=qid).first()
    if question is None:
        return None, 'Unknown practice question.'
    for name in ('marked', 'redo'):
        if name in data:
            set_flag(user, question, **{name: bool(data[name])})
    return flags(user, [question.qid]).get(question.qid, {'marked': False, 'redo': False}), None


def flags(user, qids):
    """{qid: {marked, redo}} for the questions that have a flag."""
    rows = PracticeFlag.objects.filter(user=user, question__qid__in=qids).values_list('question__qid', 'marked', 'redo')
    return {qid: {'marked': marked, 'redo': redo} for qid, marked, redo in rows}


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

def _seconds(value, most):
    try:
        return max(0, min(int(value or 0), most))
    except (TypeError, ValueError, OverflowError):
        return 0


def _clean_session(data):
    ids = [str(q)[:60] for q in (data.get('ids') or []) if isinstance(q, str)][:SESSION_QUESTIONS]
    known = set(practice_questions().filter(qid__in=ids).values_list('qid', flat=True))
    ids = [q for q in ids if q in known]
    state = {}
    for qid, v in (data.get('st') or {}).items() if isinstance(data.get('st'), dict) else []:
        if qid in known and isinstance(v, dict):
            state[qid] = {'w': [clean_answer(x) for x in (v.get('w') or [])][:20], 's': bool(v.get('s')),
                          'r': bool(v.get('r')), 'a': clean_answer(v.get('a')), 'x': clean_letters(v.get('x'))}
    marked = {q: True for q, v in (data.get('marked') or {}).items() if q in known and v} if isinstance(data.get('marked'), dict) else {}
    try:
        index = max(0, min(int(data.get('i') or 0), max(len(ids) - 1, 0)))
    except (TypeError, ValueError):
        index = 0
    limit = _seconds(data.get('limit'), MAX_TIME)
    subject = data.get('subject') if data.get('subject') in ('math', 'english') else 'math'
    homework = str(data.get('homework') or '')[:80]
    if homework and not Test.objects.filter(slug=homework, kind='homework').exists():
        homework = ''
    return {'question_ids': ids, 'state': state, 'marked': marked, 'index': index, 'subject': subject,
            'time_limit': limit, 'time_left': _seconds(data.get('left'), limit),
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


# Highlight colours and underline styles offered by the toolbar on the question screen (static/js/exam.js).
HIGHLIGHT_STYLES = ('yellow', 'blue', 'pink', 'solid', 'dashed', 'dotted')
MAX_HIGHLIGHTS = 100


def _clean_highlights(raw):
    out = []
    for h in raw if isinstance(raw, list) else []:
        if not isinstance(h, dict) or h.get('p') not in ('l', 'r') or h.get('c') not in HIGHLIGHT_STYLES:
            continue
        start, end = h.get('s'), h.get('e')
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= 20000:
            continue
        out.append({'p': h['p'], 's': start, 'e': end, 'c': h['c'],
                    'q': str(h.get('q') or '')[:600], 'n': str(h.get('n') or '').strip()[:1000]})
    return out[:MAX_HIGHLIGHTS]


def question_notes(user, qids):
    """{qid: {text, hl, words}} for the questions this student wrote on."""
    out = {}
    rows = QuestionNote.objects.filter(user=user, question__qid__in=qids).values_list('question__qid', 'text', 'highlights')
    for qid, text, highlights in rows:
        out[qid] = {'text': text, 'hl': highlights, 'words': []}
    for note in VocabNote.objects.filter(user=user, question__qid__in=qids).select_related('question').order_by('created_at'):
        row = out.setdefault(note.question.qid, {'text': '', 'hl': [], 'words': []})
        row['words'].append({'id': note.pk, 'word': note.word, 'meaning': note.meaning})
    return out


def save_question_note(user, data):
    """Save the note and highlights of one question (both replace what was there; empty = delete). Returns an error or None."""
    qid = data.get('qid')
    question = Question.objects.filter(qid=qid, module__isnull=False, test__is_active=True).first() if isinstance(qid, str) else None
    if question is None:
        return 'Unknown question.'
    raw = data.get('text')
    text = raw.strip()[:5000] if isinstance(raw, str) else ''
    highlights = _clean_highlights(data.get('hl'))
    if text or highlights:
        QuestionNote.objects.update_or_create(user=user, question=question, defaults={'text': text, 'highlights': highlights})
    else:
        QuestionNote.objects.filter(user=user, question=question).delete()
    return None


def notes_list(user, q=''):
    """Question notes for the My notes page, newest first, each with the page where its question can be opened again."""
    submitted = set(user.submissions.values_list('test_id', flat=True))
    practisable = set(practice_questions().filter(notes__user=user).values_list('pk', flat=True))
    rows = []
    for note in QuestionNote.objects.filter(user=user).select_related('question__test'):
        question = note.question
        haystack = ' '.join([note.text, question.skill, *(f"{h['q']} {h['n']}" for h in note.highlights)]).lower()
        if q and q.lower() not in haystack:
            continue
        if question.pk in practisable:
            url, label = reverse('practice_question', args=[question.qid]), 'Open question'
        elif question.test.kind != 'mock' or not question.test.is_active:
            url, label = '', ''
        elif question.test_id in submitted:
            url, label = reverse('test_review', args=[question.test.slug]), 'Open review'
        else:
            url, label = reverse('test_start', args=[question.test.slug]), 'Open test'
        rows.append({'note': note, 'question': question, 'url': url, 'label': label})
    return rows
