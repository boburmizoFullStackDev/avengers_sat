import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from attempts.views import _api_login_required, _json_body
from exams.models import DIFFICULTY_CHOICES, SUBJECT_CHOICES, Test

from . import services
from .models import PracticeAttempt, PracticeSession, VocabNote

COUNTS = [10, 20, 30, 0]


def _subjects(user):
    allowed = user.profile.subject_list
    return [(k, v) for k, v in SUBJECT_CHOICES if k in allowed]


@login_required
def practice(request):
    subjects = _subjects(request.user)
    subject = request.GET.get('subject') if request.GET.get('subject') in dict(subjects) else subjects[0][0]
    tried = {s['skill']: s for s in services.skill_accuracy(request.user, subject)}
    skills = []
    for skill, n in services.bank_skills(subject):
        t = tried.get(skill, {})
        done = min(t.get('n', 0), n)
        skills.append({'skill': skill, 'n': n, 'tried': done, 'pct': round(100 * done / n) if n else 0,
                       'first_try': t.get('first_try', 0)})
    return render(request, 'practice/practice.html', {
        'subjects': subjects,
        'subject': subject,
        'subject_label': dict(subjects)[subject],
        'skills': skills,
        'chosen_skill': request.GET.get('skill', ''),
        'difficulties': DIFFICULTY_CHOICES,
        'counts': COUNTS,
        'total': services.bank_questions(subject).count(),
        'sessions': PracticeSession.objects.filter(user=request.user)[:8],
    })


def _session_page(request, *, mode, questions, session=None, title='', subject='math', homework=''):
    qids = [q['qid'] for q in questions]
    return render(request, 'practice/session.html', {
        'title': title,
        'subject': subject,
        'questions': questions,
        'session': session,
        'config': {
            'user': request.user.pk, 'mode': mode, 'title': title, 'subject': subject, 'homework': homework,
            'history': services.history(request.user, qids),
        },
    })


@login_required
def practice_new(request):
    subjects = dict(_subjects(request.user))
    subject = request.GET.get('subject', '')
    if subject not in subjects:
        return redirect('practice')
    skill = request.GET.get('skill', '')
    difficulty = request.GET.get('difficulty', '')
    try:
        count = int(request.GET.get('count', 10))
    except ValueError:
        count = 10
    ids = services.pick_questions(request.user, subject, skill, difficulty, count, request.GET.get('only_new') == '1')
    if not ids:
        messages.info(request, 'No questions match these filters. Try other ones.')
        return redirect(f"/practice/?subject={subject}")
    parts = [subjects[subject], skill or 'all skills', dict(DIFFICULTY_CHOICES).get(difficulty, '')]
    title = ' · '.join(p for p in parts if p)
    return _session_page(request, mode='new', questions=services.bundle(ids), title=title, subject=subject,
                         session={'ids': ids})


@login_required
def practice_session_local(request):
    """The unsaved session kept in this browser: the page loads its questions by API."""
    return _session_page(request, mode='local', questions=[], title='Practice session')


@login_required
def practice_session(request, id):
    session = get_object_or_404(PracticeSession, pk=id, user=request.user)
    return _session_page(request, mode='saved', questions=services.bundle(session.question_ids),
                         session=session.as_client(), title=session.title, subject=session.subject,
                         homework=session.homework)


@login_required
def homework_list(request):
    tests = list(Test.objects.active().filter(kind='homework').for_subjects(request.user.profile.subject_list))
    rows = []
    for t in tests:
        qids = list(t.questions.filter(module__isnull=False).values_list('qid', flat=True))
        solved = PracticeAttempt.objects.filter(user=request.user, question__qid__in=qids, solved=True).count()
        saved = PracticeSession.objects.filter(user=request.user, homework=t.slug).first()
        rows.append({'test': t, 'total': len(qids), 'solved': solved, 'saved': saved})
    return render(request, 'practice/homework_list.html', {'rows': rows})


@login_required
def homework(request, slug):
    test = get_object_or_404(Test, slug=slug, kind='homework', is_active=True)
    saved = PracticeSession.objects.filter(user=request.user, homework=slug).first()
    if saved:
        return redirect('practice_session', id=saved.pk)
    qids = list(test.questions.filter(module__isnull=False).order_by('module__order', 'order').values_list('qid', flat=True))
    return _session_page(request, mode='homework', questions=services.bundle(qids), title=test.title,
                         subject=test.subject, homework=slug, session={'ids': qids})


@login_required
def notes(request):
    q = request.GET.get('q', '').strip()
    items = VocabNote.objects.filter(user=request.user).select_related('question')
    if q:
        from django.db.models import Q
        items = items.filter(Q(word__icontains=q) | Q(meaning__icontains=q) | Q(context__icontains=q))
    if request.method == 'POST':
        note, error = services.add_note(request.user, request.POST.get('word'), request.POST.get('meaning'),
                                        context=request.POST.get('context'))
        if error:
            messages.error(request, error)
        else:
            messages.success(request, f'Saved "{note.word}".')
        return redirect('notes')
    return render(request, 'practice/notes.html', {'notes': items, 'q': q, 'count': items.count()})


@require_POST
@login_required
def note_delete(request, id):
    VocabNote.objects.filter(user=request.user, pk=id).delete()
    messages.info(request, 'Note deleted.')
    return redirect('notes')


@require_POST
@login_required
def session_delete(request, id):
    PracticeSession.objects.filter(user=request.user, pk=id).delete()
    messages.info(request, 'Session deleted.')
    return redirect('results')


# ---------- JSON endpoints ----------

@_api_login_required
def api_questions(request):
    ids = [q for q in request.GET.get('ids', '').split(',') if q][:200]
    return JsonResponse({'questions': services.bundle(ids), 'history': services.history(request.user, ids)})


@require_POST
@_api_login_required
def api_check(request):
    data = _json_body(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    if data.get('solution'):
        payload, error = services.solution(request.user, data.get('qid'))
    else:
        payload, error = services.check(request.user, data.get('qid'), data.get('answer'), bool(data.get('reveal')),
                                        data.get('seconds'))
    if error:
        return JsonResponse({'error': error}, status=400)
    return JsonResponse(payload)


@require_http_methods(['POST', 'PUT'])
@_api_login_required
def api_sessions(request):
    """POST {session}: save a new session to Results. PUT {session with id}: update it."""
    data = _json_body(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    session, error = services.save_session(request.user, data, data.get('serverId') if request.method == 'PUT' else None)
    if error:
        return JsonResponse({'error': error}, status=400)
    return JsonResponse({'session': session.as_client()})


@require_http_methods(['DELETE'])
@_api_login_required
def api_session_delete(request, id):
    deleted, _ = PracticeSession.objects.filter(user=request.user, pk=id).delete()
    return JsonResponse({'deleted': bool(deleted)})


@require_http_methods(['GET', 'POST'])
@_api_login_required
def api_notes(request):
    if request.method == 'GET':
        items = VocabNote.objects.filter(user=request.user).select_related('question')
        q = request.GET.get('q', '').strip()
        if q:
            items = items.filter(word__icontains=q)
        return JsonResponse({'notes': [n.as_client() for n in items[:500]]})
    data = _json_body(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    note, error = services.add_note(request.user, data.get('word'), data.get('meaning'), data.get('qid'), data.get('context'))
    if error:
        return JsonResponse({'error': error}, status=400)
    return JsonResponse({'note': note.as_client()})


@require_http_methods(['DELETE'])
@_api_login_required
def api_note_delete(request, id):
    deleted, _ = VocabNote.objects.filter(user=request.user, pk=id).delete()
    return JsonResponse({'deleted': bool(deleted)})

