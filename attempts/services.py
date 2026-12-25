"""Tests in progress, submitting, re-grading and ranking (sat_makon TECHNICAL.md §6).

Scores are always re-graded from the current answer keys when they are shown, so fixing a wrong key
corrects every result. The stored Submission.score is only the score at submit time.
"""
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.db import IntegrityError, transaction
from django.utils import timezone

from exams.adaptive import routes_for, section_route, taken_modules, taken_qids, test_structure
from exams.figures import render_figure
from exams.grading import clean_answer, grade, key_dict, key_text, mistake_for

from .models import Submission, TestProgress

OVERTIME_GRACE_SEC = 60        # more than 1 minute over the limit = overtime
AUTO_SUBMIT_GRACE_SEC = 120    # wait for the browser's last autosave before submitting on the server


# ---------- grading with the current keys ----------

class Grader:
    """Grades any number of answer sets for one test with one DB read."""

    def __init__(self, test):
        self.test = test
        self.structure = test_structure(test)
        self.questions = {q.qid: q for q in test.questions.select_related('key', 'module')}
        self.keys = {qid: key_dict(q.key, q.type) for qid, q in self.questions.items() if hasattr(q, 'key')}

    def grade(self, answers):
        answers = answers or {}
        qids = taken_qids(self.test, self.keys, answers, self.structure)
        result = grade(self.keys, answers, qids)
        result['routes'] = routes_for(self.test, self.keys, answers, self.structure)
        return result

    def taken_modules(self, answers):
        return taken_modules(self.test, self.keys, answers or {}, self.structure)


def public_question(q):
    """A question as the browser may see it before submitting: no answer, solution or explanation."""
    return {
        'qid': q.qid,
        'type': q.type,
        'text': q.text,
        'skill': q.skill,
        'figure': str(render_figure(q.figure)),
        'choices': [{'id': c.get('id'), 'text': c.get('text', ''), 'figure': str(render_figure(c.get('figure')))}
                    for c in (q.choices or [])],
    }


def test_bundle(test):
    """Modules and questions for the test screen (no answer keys)."""
    structure = test_structure(test)
    questions = {q.qid: q for q in test.questions.filter(module__isnull=False)}
    return {
        'slug': test.slug,
        'title': test.title,
        'subject': test.subject,
        'minutes': test.minutes,
        'isAdaptive': test.is_adaptive,
        'modules': [{
            'order': m.order, 'name': m.name, 'section': m.section, 'minutes': m.minutes, 'route': m.route,
            'questions': [public_question(questions[q]) for q in qids if q in questions],
        } for m, qids in structure],
    }


# ---------- progress ----------

def _ms_to_dt(ms, default):
    try:
        dt = datetime.fromtimestamp(int(ms) / 1000, tz=dt_timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return default
    now = timezone.now()
    if dt > now or dt < now - timedelta(days=60):
        return default
    return dt


def _clean_answers(test_qids, raw):
    if not isinstance(raw, dict):
        return {}
    out = {}
    for qid, v in raw.items():
        if qid in test_qids:
            v = clean_answer(v)
            if v:
                out[qid] = v
    return out


def clean_letters(raw):
    """Eliminated choices as sent by the browser: a sorted list of A-D without repeats."""
    return sorted({v for v in raw if v in ('A', 'B', 'C', 'D')}) if isinstance(raw, list) else []


def _int_map(raw, allowed):
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k, v in raw.items():
        try:
            if int(k) in allowed:
                out[str(int(k))] = int(v)
        except (TypeError, ValueError):
            continue
    return out


def save_progress(user, item):
    """Save one test's state from the browser. Returns (status, server_state).

    status: "saved" | "stale" (the server has a newer copy) | "submitted" | "unknown".
    """
    from exams.models import Test

    test = Test.objects.filter(slug=(item or {}).get('test'), is_active=True).first()
    if test is None:
        return 'unknown', None
    if Submission.objects.filter(user=user, test=test).exists():
        return 'submitted', None
    progress = TestProgress.objects.filter(user=user, test=test).first()
    try:
        saved_at = int(item.get('savedAt') or 0)
    except (TypeError, ValueError):
        saved_at = 0
    if progress and saved_at <= progress.saved_at:
        return 'stale', progress.as_client()

    qids = set(test.questions.values_list('qid', flat=True))
    orders = set(test.modules.values_list('order', flat=True))
    now = timezone.now()
    started_at = progress.started_at if progress else _ms_to_dt(item.get('startedAt'), now)
    real = max(0, int((now - started_at).total_seconds()))
    try:
        active = min(max(0, int(item.get('activeSec') or 0)), real)
        module = max(0, min(int(item.get('module') or 0), max(len(orders) - 1, 0)))
    except (TypeError, ValueError):
        active, module = 0, 0
    cuts = item.get('cuts') if isinstance(item.get('cuts'), dict) else {}
    fields = {
        'answers': _clean_answers(qids, item.get('answers')),
        'marks': {q: True for q, v in (item.get('marks') or {}).items() if q in qids and v} if isinstance(item.get('marks'), dict) else {},
        'cuts': {q: v for q, v in ((q, clean_letters(raw)) for q, raw in cuts.items() if q in qids) if v},
        'module': module,
        'module_started': _int_map(item.get('moduleStart'), orders),
        'module_ended': _int_map(item.get('moduleEnd'), orders),
        'active_sec': active,
        'saved_at': saved_at,
    }
    if progress:
        for k, v in fields.items():
            setattr(progress, k, v)
        progress.save()
    else:
        try:
            progress = TestProgress.objects.create(user=user, test=test, started_at=started_at, **fields)
        except IntegrityError:  # two saves at once: the other one won
            return 'stale', TestProgress.objects.get(user=user, test=test).as_client()
    return 'saved', progress.as_client()


def choose_route(user, test, section, answers):
    """End of Module 1 of an adaptive section: returns only "easy" or "hard" and remembers it."""
    grader = Grader(test)
    qids = set(grader.questions)
    route = section_route(grader.structure, section, grader.keys, _clean_answers(qids, answers))
    progress, _ = TestProgress.objects.get_or_create(user=user, test=test, defaults={'started_at': timezone.now()})
    progress.routes = {**(progress.routes or {}), section: route}
    progress.save(update_fields=['routes', 'updated_at'])
    return route


# ---------- submitting ----------

def time_limit_sec(test, modules):
    """The whole test's limit in seconds (None when untimed)."""
    if test.minutes:
        return test.minutes * 60
    limits = [m.minutes for m in modules if m.minutes]
    return sum(limits) * 60 if limits else None


@transaction.atomic
def submit(user, test, payload, auto=False):
    """Grade and store a finished test. Returns (submission, created). A second submit returns the first."""
    existing = Submission.objects.filter(user=user, test=test).first()
    if existing:
        return existing, False
    grader = Grader(test)
    answers = _clean_answers(set(grader.questions), payload.get('answers'))
    result = grader.grade(answers)
    progress = TestProgress.objects.filter(user=user, test=test).first()

    now = timezone.now()
    started_at = progress.started_at if progress else _ms_to_dt(payload.get('startedAt'), now)
    real = max(0, int((now - started_at).total_seconds()))
    modules = grader.taken_modules(answers)
    module_sec = []
    overtime = False
    if test.minutes:
        duration = real
        overtime = real > test.minutes * 60 + OVERTIME_GRACE_SEC
    elif any(m.minutes for m in modules):
        raw = payload.get('moduleSec') if isinstance(payload.get('moduleSec'), list) else []
        for i, m in enumerate(modules):
            try:
                sec = max(0, int(raw[i]))
            except (IndexError, TypeError, ValueError):
                sec = 0
            if m.minutes:
                overtime = overtime or sec > m.minutes * 60 + OVERTIME_GRACE_SEC
                sec = min(sec, m.minutes * 60 + OVERTIME_GRACE_SEC)
            module_sec.append(sec)
        duration = min(sum(module_sec), real) if sum(module_sec) else real
    else:
        try:
            active = int(payload.get('activeSec') or (progress.active_sec if progress else 0))
        except (TypeError, ValueError):
            active = 0
        duration = min(max(active, 0), real) if active else real

    try:
        with transaction.atomic():
            submission = Submission.objects.create(
                user=user, test=test, answers=answers, score=result['score'], total=result['total'],
                route=result['routes'], started_at=started_at, duration_sec=duration, module_sec=module_sec,
                overtime=overtime, auto_submitted=auto,
            )
    except IntegrityError:
        return Submission.objects.get(user=user, test=test), False
    TestProgress.objects.filter(user=user, test=test).delete()
    return submission, True


def deadline(progress, grader):
    """When a timed test in progress runs out (None when untimed)."""
    limit = time_limit_sec(progress.test, grader.taken_modules(progress.answers))
    if limit is None:
        return None
    return progress.started_at + timedelta(seconds=limit)


def auto_submit_expired(user):
    """Submit timed tests whose time ran out while the student was away, with the answers saved on the server."""
    done = []
    for progress in TestProgress.objects.filter(user=user).select_related('test'):
        test = progress.test
        if not test.is_timed:
            continue
        grader = Grader(test)
        end = deadline(progress, grader)
        if end and timezone.now() > end + timedelta(seconds=AUTO_SUBMIT_GRACE_SEC):
            module_sec = []
            for m in grader.taken_modules(progress.answers):
                start, stop = progress.module_started.get(str(m.order)), progress.module_ended.get(str(m.order))
                module_sec.append(int((stop - start) / 1000) if start and stop else (m.minutes or 0) * 60)
            submission, created = submit(user, test, {'answers': progress.answers, 'moduleSec': module_sec}, auto=True)
            if created:
                done.append(submission)
    return done


# ---------- showing results ----------

def result_view(submission, review=None, grader=None):
    """Score (re-graded) and, when the test shows a review, every question with its explanation."""
    grader = grader or Grader(submission.test)
    result = grader.grade(submission.answers)
    review = submission.test.show_review if review is None else review
    items = []
    if review:
        for d in result['detail']:
            q = grader.questions[d['qid']]
            k = q.key
            own = mistake_for(k, d['given']) if q.type == 'num' and not d['correct'] else None
            items.append({
                'question': q,
                'public': public_question(q),
                'given': d['given'],
                'correct': d['correct'],
                'key': key_text(grader.keys[q.qid]),
                'answer': k.answer,
                'solution': k.solution,
                'why': k.why or {},
                'own_mistake': own,
                'mistakes': [m for m in (k.mistakes or []) if m is not own],
                'desmos_steps': k.desmos_steps or [],
            })
    return {'score': result['score'], 'total': result['total'], 'detail': result['detail'],
            'routes': result['routes'], 'items': items}


def result_summary(result):
    """Counts (correct / wrong / omitted) and per-skill accuracy, weakest skill first, from a result_view()."""
    from exams.models import Question

    detail = result['detail']
    info = {qid: (skill, subject) for qid, skill, subject in
            Question.objects.filter(qid__in=[d['qid'] for d in detail]).values_list('qid', 'skill', 'subject')}
    skills = {}
    for d in detail:
        skill, subject = info.get(d['qid'], ('', ''))
        row = skills.setdefault(skill or 'Other', {'skill': skill or 'Other', 'subject': subject, 'n': 0, 'correct': 0})
        row['n'] += 1
        row['correct'] += bool(d['correct'])
    for row in skills.values():
        row['pct'] = round(100 * row['correct'] / row['n'])
    correct = sum(bool(d['correct']) for d in detail)
    omitted = sum(1 for d in detail if not d['given'])
    return {
        'correct': correct,
        'wrong': len(detail) - correct - omitted,
        'omitted': omitted,
        'skills': sorted(skills.values(), key=lambda r: (r['pct'], r['skill'])),
    }


def rank_rows(rows):
    """Sort by higher score, then shorter time, then earlier submission. Equal scores share a rank."""
    rows.sort(key=lambda r: (-r['score'], r['submission'].duration_sec, r['submission'].submitted_at))
    rank = 0
    for i, r in enumerate(rows):
        if i == 0 or r['score'] != rows[i - 1]['score']:
            rank = i + 1
        r['rank'] = rank
    return rows


def rank_table(test, submissions=None):
    """Every submission of a test, re-graded and ranked."""
    grader = Grader(test)
    subs = submissions if submissions is not None else test.submissions.select_related('user__profile')
    rows = []
    for s in subs:
        g = grader.grade(s.answers)
        rows.append({'submission': s, 'user': s.user, 'score': g['score'], 'total': g['total'], 'routes': g['routes']})
    return rank_rows(rows)


def student_results(user):
    """The student's submissions, newest first, each with its re-graded score and rank in that test."""
    rows = []
    for s in user.submissions.select_related('test'):
        table = rank_table(s.test)
        mine = next(r for r in table if r['submission'].pk == s.pk)
        rows.append({**mine, 'test': s.test, 'of': len(table)})
    rows.sort(key=lambda r: r['submission'].submitted_at, reverse=True)
    return rows


def test_status(user, tests):
    """{test.pk: {"state": "submitted" | "in_progress", "score", "total"}} for the catalogue."""
    ids = [t.pk for t in tests]
    status = {pk: {'state': 'in_progress'} for pk in
              TestProgress.objects.filter(user=user, test_id__in=ids).values_list('test_id', flat=True)}
    for s in Submission.objects.filter(user=user, test_id__in=ids).select_related('test'):
        g = Grader(s.test).grade(s.answers)
        status[s.test_id] = {'state': 'submitted', 'score': g['score'], 'total': g['total']}
    return status


def section_estimate(score, total):
    """A rough SAT section score (200-800, steps of 10) from the share of correct answers.

    The real SAT scales every form with its own table; this is only a linear estimate so students can see a trend.
    """
    return 200 + round(60 * score / total) * 10 if total else 200


def score_progress(results):
    """Chart data for the dashboard from student_results() rows (re-graded): one point per submitted mock, oldest
    first, plus the headline (latest Math + latest R&W estimate) and the change since the previous mock."""
    points = []
    for r in sorted(results, key=lambda r: r['submission'].submitted_at):
        at = timezone.localtime(r['submission'].submitted_at)
        points.append({
            'date': at.date().isoformat(), 'label': f'{at:%b} {at.day}', 'title': r['test'].title,
            'subject': r['test'].subject, 'score': section_estimate(r['score'], r['total']),
            'correct': r['score'], 'total': r['total'],
        })
    latest = {}
    change = None
    for i, p in enumerate(points):
        latest[p['subject']] = p['score']
        if i == len(points) - 1:
            before = [q['score'] for q in points[:i] if q['subject'] == p['subject']]
            change = p['score'] - before[-1] if before else None
    head = None
    if latest:
        both = 'math' in latest and 'english' in latest
        head = {
            'value': sum(latest.values()) if both else next(iter(latest.values())),
            'out_of': 1600 if both else 800,
            'math': latest.get('math'), 'english': latest.get('english'),
            'change': change, 'change_subject': points[-1]['subject'],
        }
    return {'points': points, 'head': head, 'subjects': sorted({p['subject'] for p in points})}
