import csv
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from attempts import services as attempt_services
from attempts.models import Submission
from exams.figures import render_figure
from exams.models import SUBJECT_CHOICES, Question, Test
from practice.services import skill_accuracy
from support import services as support_services
from support.models import Feedback

from . import services


def staff_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapped


def admin_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapped


@staff_required
def dashboard(request):
    subject = request.GET.get('subject', '')
    tests = Test.objects.filter(kind='mock').annotate(n=Count('submissions'))
    if subject in dict(SUBJECT_CHOICES):
        tests = tests.filter(subject=subject)
    students = services.filter_students(services.students(), request.GET).annotate(
        n_sub=Count('submissions', distinct=True), n_practice=Count('practice_attempts', distinct=True)).order_by('-date_joined')
    page = Paginator(students, 50).get_page(request.GET.get('page'))
    countries, regions = services.location_options(request.GET)
    return render(request, 'dashboard/index.html', {
        'tests': tests, 'page': page, 'subjects': SUBJECT_CHOICES, 'countries': countries, 'regions': regions,
        'params': request.GET, 'query': _query(request, 'page'),
    })


def _query(request, *drop):
    q = request.GET.copy()
    for k in drop:
        q.pop(k, None)
    return q.urlencode()


@staff_required
def dashboard_test(request, slug):
    test = get_object_or_404(Test, slug=slug)
    rows = services.filter_rows(attempt_services.rank_table(test), request.GET)
    if request.GET.get('format') == 'csv':
        return _csv(test, rows)
    countries, regions = services.location_options(request.GET)
    tests = Test.objects.filter(kind='mock')
    return render(request, 'dashboard/test.html', {
        'test': test, 'rows': rows, 'tests': tests, 'countries': countries, 'regions': regions,
        'params': request.GET, 'query': _query(request, 'format'),
    })


def _csv(test, rows):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{test.slug}-results.csv"'
    response.write('\ufeff')  # so Excel opens UTF-8 correctly
    w = csv.writer(response)
    w.writerow(['Rank', 'Full name', 'Username', 'Email', 'Country', 'Region', 'School', 'Score', 'Total', 'Percent',
                'Time (s)', 'Overtime', 'Route', 'Submitted at'])
    for r in rows:
        s, p = r['submission'], r['user'].profile
        w.writerow([r['rank'], p.full_name, r['user'].username, r['user'].email, p.country_name, p.region_name, p.school,
                    r['score'], r['total'], round(100 * r['score'] / r['total']) if r['total'] else 0, s.duration_sec,
                    'yes' if s.overtime else '', ' '.join(f'{k}:{v}' for k, v in r['routes'].items()),
                    s.submitted_at.strftime('%Y-%m-%d %H:%M')])
    return response


@staff_required
def dashboard_student(request, id):
    student = get_object_or_404(User.objects.select_related('profile'), pk=id)
    results = attempt_services.student_results(student)
    return render(request, 'dashboard/student.html', {
        'student': student, 'profile': student.profile, 'results': results, 'skills': skill_accuracy(student),
        'can_set_password': _can_set_password(request.user, student), 'password_form': SetPasswordForm(student),
        'review_url_name': 'dashboard_student_review',
    })


@staff_required
def dashboard_student_review(request, id, slug):
    student = get_object_or_404(User, pk=id)
    submission = get_object_or_404(Submission, user=student, test__slug=slug)
    table = attempt_services.rank_table(submission.test)
    mine = next(r for r in table if r['submission'].pk == submission.pk)
    return render(request, 'dashboard/student_review.html', {
        'test': submission.test, 'submission': submission, 'student': student,
        'result': attempt_services.result_view(submission, review=True),
        'rank': mine['rank'], 'of': len(table), 'student_label': 'Student',
    })


def _can_set_password(actor, target):
    if target.is_superuser or target == actor:
        return False
    return actor.is_superuser or not target.is_staff


@require_POST
@staff_required
def dashboard_student_password(request, id):
    student = get_object_or_404(User, pk=id)
    if not _can_set_password(request.user, student):
        raise PermissionDenied
    form = SetPasswordForm(student, request.POST)
    if form.is_valid():
        form.save()
        messages.success(request, f'New password set for {student.username}. Tell them to change it after logging in.')
    else:
        for errors in form.errors.values():
            for e in errors:
                messages.error(request, e)
    return redirect('dashboard_student', id=id)


@admin_required
def dashboard_stats(request):
    try:
        days = max(7, min(int(request.GET.get('days', 30)), 365))
    except ValueError:
        days = 30
    return render(request, 'dashboard/stats.html', {'stats': services.statistics(days), 'period_options': [7, 30, 90, 365],
                                                    'unread': support_services.unread_count()})


@admin_required
def dashboard_support(request):
    items, unread = support_services.inbox(request.GET.get('show', ''))
    page = Paginator(items, 50).get_page(request.GET.get('page'))
    return render(request, 'dashboard/support.html', {'page': page, 'unread': unread, 'show': request.GET.get('show', '')})


@require_POST
@admin_required
def dashboard_support_read(request):
    ids = request.POST.getlist('ids')
    read = request.POST.get('read', '1') == '1'
    if request.POST.get('all') == '1':
        Feedback.objects.filter(is_read=not read).update(is_read=read)
    else:
        Feedback.objects.filter(pk__in=ids).update(is_read=read)
    nxt = request.POST.get('next', '')
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        nxt = 'dashboard_support'
    return redirect(nxt)


@require_POST
@admin_required
def dashboard_digest_send(request):
    sent, error = support_services.send_digest()
    if error:
        messages.error(request, error)
    else:
        messages.success(request, f"Today's report was sent ({sent} Telegram message(s)).")
    return redirect('dashboard_stats')


@admin_required
def dashboard_figures(request):
    """Every figure in the database on one page, for checking them by eye."""
    items = []
    for q in Question.objects.select_related('test').order_by('test__order', 'test__slug', 'module__order', 'order'):
        figs = []
        if q.figure:
            figs.append(('question', render_figure(q.figure)))
        for c in q.choices or []:
            if c.get('figure'):
                figs.append((f'choice {c.get("id")}', render_figure(c['figure'])))
        if figs:
            items.append({'question': q, 'figures': figs})
    return render(request, 'dashboard/figures.html', {'items': items, 'count': sum(len(i['figures']) for i in items)})
