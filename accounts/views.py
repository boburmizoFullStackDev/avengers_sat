from django.contrib import messages
from django.contrib.auth import login as auth_login, logout as auth_logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from . import geo
from .forms import ProfileForm, RegisterForm

LAST_USERNAME_COOKIE = 'last_username'


def _next_url(request, default='home'):
    nxt = request.POST.get('next') or request.GET.get('next')
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return default


def register(request):
    if request.user.is_authenticated:
        return redirect('home')
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            auth_login(request, user, backend='accounts.backends.EmailOrUsernameBackend')
            messages.success(request, f'Welcome, {user.profile.display_name}! Your account is ready.')
            response = redirect('home')
            response.set_cookie(LAST_USERNAME_COOKIE, user.email or user.username, max_age=60 * 60 * 24 * 365, samesite='Lax')
            return response
    else:
        form = RegisterForm()
    return render(request, 'accounts/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect(_next_url(request))
    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            auth_login(request, user)
            response = redirect(_next_url(request))
            response.set_cookie(LAST_USERNAME_COOKIE, user.email or user.username, max_age=60 * 60 * 24 * 365, samesite='Lax')
            return response
    else:
        form = AuthenticationForm(request, initial={'username': request.COOKIES.get(LAST_USERNAME_COOKIE, '')})
    form.fields['username'].label = 'Gmail'
    form.fields['username'].widget.attrs.update({'class': 'form-control', 'autofocus': True, 'inputmode': 'email',
                                                 'autocomplete': 'email', 'placeholder': 'name@gmail.com'})
    form.fields['password'].widget.attrs.update({'class': 'form-control'})
    if form.initial.get('username'):
        form.fields['password'].widget.attrs['autofocus'] = True
        form.fields['username'].widget.attrs.pop('autofocus', None)
    return render(request, 'accounts/login.html', {'form': form, 'next': request.GET.get('next', '')})


@require_POST
def logout_view(request):
    auth_logout(request)
    messages.info(request, 'You are logged out.')
    return redirect('login')


def password_forgot(request):
    return render(request, 'accounts/password_forgot.html')


@login_required
def password_change(request):
    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, 'Your password was changed.')
            return redirect('profile')
    else:
        form = PasswordChangeForm(request.user)
    for f in form.fields.values():
        f.widget.attrs['class'] = 'form-control'
    return render(request, 'accounts/password_change.html', {'form': form})


@login_required
def profile(request):
    from attempts.services import student_results
    from practice.services import skill_accuracy

    return render(request, 'accounts/profile.html', {
        'profile': request.user.profile,
        'results': student_results(request.user)[:5],
        'skills': skill_accuracy(request.user),
    })


@login_required
def profile_edit(request):
    profile = request.user.profile
    if request.method == 'POST':
        form = ProfileForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'Your profile was saved.')
            return redirect('profile')
        messages.error(request, 'Please fix the errors below.')
    else:
        form = ProfileForm(instance=profile)
    return render(request, 'accounts/profile_edit.html', {'form': form, 'profile': profile})


@require_GET
def regions_json(request, country_code):
    code = country_code.upper()
    if not geo.is_valid_country(code):
        return JsonResponse({'error': 'Unknown country'}, status=404)
    return JsonResponse({'country': code, 'regions': [{'code': c, 'name': n} for c, n in geo.regions(code)]})


@require_POST
@login_required
def api_exam_date(request):
    """POST {"date": "YYYY-MM-DD" | ""}: the student's SAT date, used by the dashboard countdown."""
    import datetime
    import json

    from django.utils import timezone

    try:
        raw = (json.loads(request.body.decode('utf-8') or '{}').get('date') or '').strip()
        day = datetime.date.fromisoformat(raw) if raw else None
    except (ValueError, AttributeError, UnicodeDecodeError):
        return JsonResponse({'error': 'Send a date as YYYY-MM-DD.'}, status=400)
    today = timezone.localdate()
    if day and not today <= day <= today + datetime.timedelta(days=3 * 365):
        return JsonResponse({'error': 'Choose a date from today up to three years ahead.'}, status=400)
    profile = request.user.profile
    profile.test_date = day
    profile.save(update_fields=['test_date'])
    return JsonResponse({'date': day.isoformat() if day else ''})
