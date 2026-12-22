from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from accounts import sat_dates

from .models import Test


def _mock_tests(user):
    """[(test, status)] for the student's subjects. status: {state, score, total, answered, pct}."""
    from attempts.models import TestProgress
    from attempts.services import auto_submit_expired, test_status

    auto_submit_expired(user)
    tests = list(Test.objects.active().filter(kind='mock').for_subjects(user.profile.subject_list)
                 .prefetch_related('modules'))
    status = test_status(user, tests)
    answered = {p.test_id: len(p.answers or {}) for p in TestProgress.objects.filter(user=user, test__in=tests)}
    rows = []
    for t in tests:
        s = dict(status.get(t.pk) or {'state': 'new'})
        total = t.question_count
        if s['state'] == 'submitted':
            s['pct'] = 100
        elif s['state'] == 'in_progress':
            s['answered'] = answered.get(t.pk, 0)
            s['pct'] = round(100 * s['answered'] / total) if total else 0
        else:
            s['pct'] = 0
        rows.append((t, s))
    return rows


@login_required
def home(request):
    """The student's dashboard: hero, stats, score chart + exam countdown, unfinished work, practice and results."""
    from attempts.services import score_progress, student_results
    from practice.models import PracticeSession
    from practice.services import skill_accuracy

    user = request.user
    profile = user.profile
    tests = _mock_tests(user)
    skills = skill_accuracy(user)
    tried = sum(s['n'] for s in skills)
    first_try = sum(s['first_try'] for s in skills)
    results = student_results(user)

    groups = []
    for key, label in (('math', 'Math'), ('english', 'Reading & Writing')):
        rows = sorted((s for s in skills if s['subject'] == key), key=lambda s: s['pct'])
        if rows:
            groups.append({'label': label, 'skills': rows})

    days_left = None
    if profile.test_date:
        days_left = (profile.test_date - timezone.localdate()).days

    hour = timezone.localtime().hour
    greeting = 'Good morning' if 5 <= hour < 12 else 'Good afternoon' if 12 <= hour < 17 else 'Good evening'
    return render(request, 'exams/home.html', {
        'profile': profile,
        'greeting': greeting,
        'today': timezone.localdate(),
        'sat_dates': sat_dates.options(timezone.localdate(), keep=profile.test_date),
        'progress': score_progress(results),
        'accuracy': round(100 * first_try / tried) if tried else 0,
        'tried': tried,
        'first_try': first_try,
        'tests_done': len(results),
        'tests_total': len(tests),
        'sessions_count': PracticeSession.objects.filter(user=user).count(),
        'days_left': days_left,
        'in_progress': [(t, s) for t, s in tests if s['state'] == 'in_progress'][:1],
        'next_test': next(((t, s) for t, s in tests if s['state'] == 'new'), None),
        'groups': groups,
        'recent': results[:5],
    })


@login_required
def mock_tests(request):
    """Test catalogue: mock tests for the student's subjects, with their status."""
    return render(request, 'exams/tests.html', {'tests': _mock_tests(request.user)})
