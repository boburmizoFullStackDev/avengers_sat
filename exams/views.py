from django.shortcuts import render

from .models import Test


def home(request):
    """Test catalogue: mock tests for the student's subjects, with their status."""
    tests = Test.objects.active().filter(kind='mock').prefetch_related('modules')
    subjects = None
    if request.user.is_authenticated:
        subjects = request.user.profile.subject_list
        tests = tests.for_subjects(subjects)
    tests = list(tests)
    status = {}
    if request.user.is_authenticated:
        from attempts.services import auto_submit_expired, test_status
        auto_submit_expired(request.user)
        status = test_status(request.user, tests)
    return render(request, 'exams/home.html', {
        'tests': [(t, status.get(t.pk)) for t in tests],
        'subjects': subjects,
    })
