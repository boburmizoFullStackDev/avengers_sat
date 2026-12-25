import json

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from exams.models import Test

from . import services
from .models import Submission, TestProgress

MAX_BODY = 256 * 1024


def _json_body(request):
    if len(request.body) > MAX_BODY:
        return None
    try:
        data = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _api_login_required(view):
    """Like @login_required, but answers 401 JSON instead of redirecting (the browser keeps its local copy)."""
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Your session has ended. Please log in again.'}, status=401)
        return view(request, *args, **kwargs)
    wrapped.__name__ = view.__name__
    return wrapped


def _mock_test(slug):
    test = get_object_or_404(Test, slug=slug, is_active=True)
    if test.kind != 'mock':
        raise Http404('This set is solved in Practice.')
    return test


@login_required
def test_start(request, slug):
    test = _mock_test(slug)
    services.auto_submit_expired(request.user)
    if Submission.objects.filter(user=request.user, test=test).exists():
        return redirect('test_review', slug=slug)
    if TestProgress.objects.filter(user=request.user, test=test).exists():
        return redirect('test_take', slug=slug)
    return render(request, 'attempts/test_start.html', {'test': test, 'modules': test.modules.all()})


@login_required
def test_take(request, slug):
    from practice.services import question_notes

    test = _mock_test(slug)
    services.auto_submit_expired(request.user)
    if Submission.objects.filter(user=request.user, test=test).exists():
        return redirect('test_review', slug=slug)
    progress = TestProgress.objects.filter(user=request.user, test=test).first()
    bundle = services.test_bundle(test)
    return render(request, 'attempts/test_take.html', {
        'test': test,
        'bundle': bundle,
        'notes': question_notes(request.user, [q['qid'] for m in bundle['modules'] for q in m['questions']]),
        'server_state': progress.as_client() if progress else None,
    })


@login_required
def test_review(request, slug):
    from practice.services import question_notes

    test = get_object_or_404(Test, slug=slug)
    submission = get_object_or_404(Submission, user=request.user, test=test)
    table = services.rank_table(test)
    mine = next(r for r in table if r['submission'].pk == submission.pk)
    result = services.result_view(submission)
    notes = question_notes(request.user, [item['question'].qid for item in result['items']])
    for item in result['items']:
        item['note'] = notes.get(item['question'].qid)
    return render(request, 'attempts/test_review.html', {
        'test': test,
        'submission': submission,
        'result': result,
        'summary': services.result_summary(result),
        'rank': mine['rank'],
        'of': len(table),
        'student': request.user,
    })


@login_required
def results(request):
    from practice.models import PracticeSession
    from practice.services import skill_accuracy

    return render(request, 'attempts/results.html', {
        'results': services.student_results(request.user),
        'sessions': PracticeSession.objects.filter(user=request.user),
        'skills': skill_accuracy(request.user),
    })


# ---------- JSON endpoints ----------

@_api_login_required
def api_progress(request):
    """GET: every test in progress. PUT/POST {items: [state, ...]}: save; returns each test's status."""
    if request.method == 'GET':
        services.auto_submit_expired(request.user)
        items = {p.test.slug: p.as_client() for p in TestProgress.objects.filter(user=request.user).select_related('test')}
        submitted = list(Submission.objects.filter(user=request.user).values_list('test__slug', flat=True))
        return JsonResponse({'items': items, 'submitted': submitted})
    if request.method not in ('PUT', 'POST'):
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    data = _json_body(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    items = data.get('items') if isinstance(data.get('items'), list) else [data]
    out = {}
    for item in items[:20]:
        if isinstance(item, dict):
            status, state = services.save_progress(request.user, item)
            out[str(item.get('test'))] = {'status': status, 'state': state}
    return JsonResponse({'results': out})


@require_POST
@_api_login_required
def api_route(request, slug):
    test = _mock_test(slug)
    if not test.is_adaptive:
        return JsonResponse({'error': 'This test is not adaptive.'}, status=400)
    data = _json_body(request)
    if data is None or data.get('section') not in ('math', 'rw'):
        return JsonResponse({'error': 'Send {section, answers}.'}, status=400)
    if Submission.objects.filter(user=request.user, test=test).exists():
        return JsonResponse({'error': 'This test is already submitted.'}, status=409)
    route = services.choose_route(request.user, test, data['section'], data.get('answers'))
    return JsonResponse({'route': route})


@require_POST
@_api_login_required
def api_submit(request, slug):
    test = _mock_test(slug)
    data = _json_body(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    submission, created = services.submit(request.user, test, data)
    result = services.result_view(submission, review=False)
    return JsonResponse({
        'created': created,
        'score': result['score'],
        'total': result['total'],
        'durationSec': submission.duration_sec,
        'review': reverse('test_review', args=[test.slug]),
    })
