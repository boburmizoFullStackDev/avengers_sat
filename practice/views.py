import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from attempts.views import _api_login_required, _json_body
from exams.models import DIFFICULTY_CHOICES, SUBJECT_CHOICES, TOPIC_SEP, Test

from . import services
from .models import PracticeAttempt, PracticeSession, QuestionNote, VocabNote

COUNTS = [10, 20, 30, 40]


def _subjects(user):
    allowed = user.profile.subject_list
    return [(k, v) for k, v in SUBJECT_CHOICES if k in allowed]


@login_required
def practice(request):
    subjects = _subjects(request.user)
    totals = {key: services.bank_questions(key).count() for key, _ in subjects}
    subject = request.GET.get('subject')
    if subject not in totals:  # no choice made: open the first subject that has questions
        subject = next((key for key in totals if totals[key]), subjects[0][0])
    rows = services.bank_rows(request.user, subject)
    return render(request, 'practice/practice.html', {
        'subjects': [(key, label, totals[key]) for key, label in subjects],
        'subject': subject,
        'subject_label': dict(subjects)[subject],
        'tree': services.topic_tree(rows),
        'difficulties': DIFFICULTY_CHOICES,
        'solved_choices': services.SOLVED_CHOICES,
        'marked_choices': services.MARKED_CHOICES,
        'redo_choices': services.REDO_CHOICES,
        'counts': COUNTS,
        'max_count': services.SESSION_QUESTIONS,
        'pace': services.PACE[subject],
        'total': totals[subject],
        'facets': {'rows': services.facets(rows), 'states': {k: sorted(v) for k, v in services.SOLVED_STATES.items()},
                   'sep': TOPIC_SEP, 'unsorted': services.UNSORTED},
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
            'history': services.history(request.user, qids), 'flags': services.flags(request.user, qids),
            'notes': services.question_notes(request.user, qids),
        },
    })


@login_required
def practice_new(request):
    subjects = dict(_subjects(request.user))
    subject = request.GET.get('subject', '')
    if subject not in subjects:
        return redirect('practice')
    filters = services.Filters.from_query(request.GET)
    if request.GET.get('start'):    # the play button of one topic
        filters.topics = [request.GET['start']]
    count = request.GET.get('count', '10')
    try:
        count = max(1, int(request.GET.get('custom', '') if count == 'custom' else count))
    except ValueError:
        count = 10
    ids = services.pick_questions(request.user, subject, filters, count)
    if not ids:
        messages.info(request, 'No questions match these filters. Try other ones.')
        return redirect(f"/practice/?subject={subject}")
    limit = services.PACE[subject] * len(ids) if request.GET.get('timing') == 'timed' else 0
    names = [t.split(TOPIC_SEP)[-1] for t in filters.topics]
    levels = dict(DIFFICULTY_CHOICES)
    parts = [subjects[subject], ', '.join(names) if 0 < len(names) < 4 else f'{len(names)} topics' if names else 'all topics',
             ', '.join(levels[d] for d in filters.difficulties), 'Timed' if limit else '']
    title = ' · '.join(p for p in parts if p)[:200]
    return _session_page(request, mode='new', questions=services.bundle(ids), title=title, subject=subject,
                         session={'ids': ids, 'limit': limit, 'left': limit})


@login_required
def practice_session_local(request):
    """The unsaved session kept in this browser: the page loads its questions by API."""
    return _session_page(request, mode='local', questions=[], title='Practice session')


@login_required
def practice_question(request, qid):
    """One question on its own (opened from My notes). It does not touch the session kept in the browser."""
    question = get_object_or_404(services.practice_questions(), qid=qid)
    return _session_page(request, mode='single', questions=services.bundle([qid]), title=question.skill or 'Practice question',
                         subject=question.subject, session={'ids': [qid]})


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
    return render(request, 'practice/notes.html', {
        'notes': items, 'q': q, 'count': items.count(), 'question_notes': services.notes_list(request.user, q),
    })


@require_POST
@login_required
def note_delete(request, id):
    VocabNote.objects.filter(user=request.user, pk=id).delete()
    messages.info(request, 'Note deleted.')
    return redirect('notes')


@require_POST
@login_required
def question_note_delete(request, id):
    QuestionNote.objects.filter(user=request.user, pk=id).delete()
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
    ids = [q for q in request.GET.get('ids', '').split(',') if q][:services.SESSION_QUESTIONS]
    return JsonResponse({'questions': services.bundle(ids), 'history': services.history(request.user, ids),
                         'flags': services.flags(request.user, ids),
                         'notes': services.question_notes(request.user, ids)})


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
                                        data.get('seconds'), clean=bool(data.get('clean')))
    if error:
        return JsonResponse({'error': error}, status=400)
    return JsonResponse(payload)


@require_POST
@_api_login_required
def api_flag(request):
    """{qid, marked?, redo?}: Mark for Review and the redo list, remembered for the question bank filters."""
    data = _json_body(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    flags, error = services.flag_question(request.user, data.get('qid'), data)
    if error:
        return JsonResponse({'error': error}, status=400)
    return JsonResponse(flags)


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


@require_POST
@_api_login_required
def api_question_notes(request):
    """{qid, text, hl}: the student's note and highlights on one question (practice, homework or mock)."""
    data = _json_body(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    error = services.save_question_note(request.user, data)
    if error:
        return JsonResponse({'error': error}, status=400)
    return JsonResponse({'saved': True})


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

