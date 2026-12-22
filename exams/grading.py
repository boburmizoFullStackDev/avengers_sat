"""Grading rules (same as sat_makon TECHNICAL.md §6.4).

- mc:  the given letter must equal the key (case-insensitive).
- num: parse_number() accepts 3.5, .6667, -1/3, 7/2 (max 6 characters). The value must be within
       0.0006 × max(1, |answer|) of any accepted answer, or within the key's custom tolerance.
       This accepts SAT-style truncated decimals like .3333 for 1/3.

Keys are plain dicts {qid: {"type", "answer", "tolerance", "show"}} so grading never needs the DB;
`load_keys()` builds them from AnswerKey rows.
"""
import math
import re
from fractions import Fraction

MAX_ANSWER_CHARS = 6
MAX_STORED_CHARS = 10
_FRACTION = re.compile(r'^-?\d+/\d+$')
_DECIMAL = re.compile(r'^-?(\d+\.?\d*|\.\d+)$')


def parse_number(raw):
    """Student grid-in text -> float, or NaN when it is not a valid SAT answer."""
    s = re.sub(r'\s+', '', str(raw if raw is not None else '')).replace(',', '.', 1)
    if not s or len(s) > MAX_ANSWER_CHARS:
        return math.nan
    if _FRACTION.match(s):
        a, b = s.split('/')
        return math.nan if int(b) == 0 else int(a) / int(b)
    if _DECIMAL.match(s):
        return float(s)
    return math.nan


def clean_answer(value):
    """What is stored for one answer: a trimmed string of at most 10 characters."""
    return str(value if value is not None else '').strip()[:MAX_STORED_CHARS]


def is_correct(key, given):
    if not key or given is None or str(given).strip() == '':
        return False
    if key['type'] == 'mc':
        return str(given).strip().upper() == str(key['answer']).upper()
    v = parse_number(given)
    if math.isnan(v):
        return False
    answers = key['answer'] if isinstance(key['answer'], list) else [key['answer']]
    for a in answers:
        a = float(a)
        tol = key.get('tolerance')
        if tol is None:
            tol = 0.0006 * max(1, abs(a))
        if abs(v - a) < tol:
            return True
    return False


def key_text(key):
    """The correct answer as shown to the student after submitting."""
    if key.get('show'):
        return key['show']
    if key['type'] == 'mc':
        return str(key['answer'])
    answers = key['answer'] if isinstance(key['answer'], list) else [key['answer']]
    return ' or '.join(_format_number(a) for a in answers)


def _format_number(a):
    a = float(a)
    if a.is_integer():
        return str(int(a))
    frac = Fraction(a).limit_denominator(100)
    if abs(float(frac) - a) < 1e-9 and frac.denominator <= 12:
        return f'{frac.numerator}/{frac.denominator}'
    return f'{a:.4g}'


def grade(keys, answers, qids=None):
    """Grade `answers` against `keys`, only for `qids` (default: every key), in that order.

    Returns {"detail": [{qid, given, correct, key}], "score": int, "total": int}.
    """
    answers = answers or {}
    qids = list(keys) if qids is None else [q for q in qids if q in keys]
    detail = [{
        'qid': q,
        'given': answers.get(q, ''),
        'correct': is_correct(keys[q], answers.get(q)),
        'key': key_text(keys[q]),
    } for q in qids]
    return {'detail': detail, 'score': sum(d['correct'] for d in detail), 'total': len(detail)}


def key_dict(answer_key, qtype):
    return {'type': qtype, 'answer': answer_key.answer, 'tolerance': answer_key.tolerance, 'show': answer_key.show}


def load_keys(questions):
    """{qid: key dict} for a queryset/list of Question objects (with their AnswerKey)."""
    from .models import AnswerKey

    qs = AnswerKey.objects.filter(question__in=questions).select_related('question')
    return {k.question.qid: key_dict(k, k.question.type) for k in qs}


def mistake_for(answer_key, given):
    """The listed mistake that matches the student's wrong grid-in answer, if any."""
    v = parse_number(given)
    if math.isnan(v):
        return None
    for m in answer_key.mistakes or []:
        try:
            if abs(v - float(m.get('answer'))) < 1e-9:
                return m
        except (TypeError, ValueError):
            continue
    return None
