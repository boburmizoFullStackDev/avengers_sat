"""Queries behind the staff dashboard (sat_makon TECHNICAL.md §7). Staff and the admin see every student."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from accounts import geo
from accounts.models import SUBJECT_CHOICES, Profile
from attempts.models import Submission, TestProgress
from practice.models import PracticeAttempt


def students():
    return User.objects.filter(is_staff=False).select_related('profile')


def filter_students(qs, params):
    """Filter a User queryset by ?q=, ?subject=, ?country=, ?region=."""
    q = (params.get('q') or '').strip()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(profile__full_name__icontains=q) | Q(email__icontains=q)
                       | Q(profile__school__icontains=q))
    subject = params.get('subject')
    if subject in dict(SUBJECT_CHOICES):
        # JSON list contains: done in Python for SQLite/PostgreSQL portability
        ids = [p.user_id for p in Profile.objects.filter(user__in=qs).only('user_id', 'subjects') if subject in p.subject_list]
        qs = qs.filter(pk__in=ids)
    if params.get('country'):
        qs = qs.filter(profile__country=params['country'])
        if params.get('region'):
            qs = qs.filter(profile__region=params['region'])
    return qs


def location_options(params):
    """Countries students come from, and regions of the chosen country, for filter dropdowns."""
    countries = sorted({c for c in Profile.objects.filter(user__is_staff=False).values_list('country', flat=True) if c},
                       key=lambda c: (c != geo.DEFAULT_COUNTRY, geo.country_name(c)))
    country = params.get('country') or ''
    regions = []
    if country:
        present = set(Profile.objects.filter(country=country).values_list('region', flat=True))
        regions = [(c, n) for c, n in geo.regions(country) if c in present]
    return [(c, geo.country_name(c)) for c in countries], regions


def filter_rows(rows, params):
    """Filter ranked rows (from attempts.services.rank_table) by country and region, keeping ranks."""
    country, region = params.get('country'), params.get('region')
    out = []
    for r in rows:
        p = r['user'].profile
        if country and p.country != country:
            continue
        if region and p.region != region:
            continue
        out.append(r)
    return out


def statistics(days=30):
    since = timezone.now() - timedelta(days=days)
    studs = students()
    profiles = Profile.objects.filter(user__is_staff=False)
    by_country = {}
    by_region = {}
    by_subject = {k: 0 for k, _ in SUBJECT_CHOICES}
    for p in profiles.only('country', 'region', 'subjects'):
        by_country[p.country] = by_country.get(p.country, 0) + 1
        if p.region:
            by_region[(p.country, p.region)] = by_region.get((p.country, p.region), 0) + 1
        for s in p.subject_list:
            by_subject[s] += 1
    signups = (studs.filter(date_joined__gte=since).annotate(day=TruncDate('date_joined')).values('day')
               .annotate(n=Count('id')).order_by('day'))

    def active_since(delta):
        t = timezone.now() - delta
        ids = set(Submission.objects.filter(submitted_at__gte=t).values_list('user_id', flat=True))
        ids |= set(TestProgress.objects.filter(updated_at__gte=t).values_list('user_id', flat=True))
        ids |= set(PracticeAttempt.objects.filter(updated_at__gte=t).values_list('user_id', flat=True))
        return len(ids)

    skills = (PracticeAttempt.objects.filter(Q(tries__gt=0) | Q(revealed=True))
              .values('question__subject', 'question__skill')
              .annotate(n=Count('id'), first=Count('id', filter=Q(correct=True)), students=Count('user', distinct=True))
              .order_by('question__subject', 'question__skill'))
    return {
        'total': studs.count(),
        'signups': list(signups),
        'signup_max': max([s['n'] for s in signups] or [1]),
        'by_subject': [(dict(SUBJECT_CHOICES)[k], v) for k, v in by_subject.items()],
        'by_country': sorted(((geo.country_name(c) or c, n) for c, n in by_country.items()), key=lambda x: -x[1]),
        'by_region': sorted(((geo.region_name(c, r) or r, geo.country_name(c), n) for (c, r), n in by_region.items()),
                            key=lambda x: -x[2])[:40],
        'active_day': active_since(timedelta(days=1)),
        'active_week': active_since(timedelta(days=7)),
        'active_month': active_since(timedelta(days=30)),
        'submissions': list(Submission.objects.values('test__slug', 'test__title').annotate(n=Count('id')).order_by('-n')),
        'skills': [{'subject': s['question__subject'], 'skill': s['question__skill'] or 'Other', 'n': s['n'],
                    'first': s['first'], 'students': s['students'], 'pct': round(100 * s['first'] / s['n']) if s['n'] else 0}
                   for s in skills],
        'days': days,
    }
