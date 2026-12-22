"""Support messages and the daily Telegram digest (sat_makon TECHNICAL.md §8)."""
import hashlib
import json
import urllib.error
import urllib.request
from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.utils import timezone

from .models import CATEGORY_CHOICES, Feedback

DAILY_LIMIT = 8
TELEGRAM_CHUNK = 3800


def client_ip(request):
    return (request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR') or '').strip()


def sender_key(request):
    if request.user.is_authenticated:
        return f'u:{request.user.pk}'
    digest = hashlib.sha256(f'{settings.SECRET_KEY}:{client_ip(request)}'.encode()).hexdigest()[:24]
    return f'ip:{digest}'


def day_bounds(day=None):
    """Start and end of a Tashkent day (the project time zone)."""
    day = day or timezone.localdate()
    start = timezone.make_aware(datetime.combine(day, time.min))
    return start, start + timedelta(days=1)


def add_feedback(request, data):
    """Store a support message. Returns (feedback, error, http_status)."""
    message = str(data.get('message') or '').strip()[:2000]
    contact = str(data.get('contact') or '').strip()[:200]
    category = data.get('category') if data.get('category') in dict(CATEGORY_CHOICES) else 'other'
    if not message:
        return None, 'Write a message first.', 400
    if not request.user.is_authenticated and not contact:
        return None, 'Leave a contact (Telegram or phone) so we can answer you.', 400
    key = sender_key(request)
    start, end = day_bounds()
    if Feedback.objects.filter(sender_key=key, created_at__gte=start, created_at__lt=end).count() >= DAILY_LIMIT:
        return None, f'You can send up to {DAILY_LIMIT} messages a day. Please try again tomorrow.', 429
    return Feedback.objects.create(
        user=request.user if request.user.is_authenticated else None, category=category, message=message,
        contact=contact, page=str(data.get('page') or '')[:200], sender_key=key,
    ), None, 200


# ---------- daily digest ----------

def day_stats(day=None):
    from attempts.models import Submission, TestProgress
    from practice.models import PracticeAttempt

    start, end = day_bounds(day)
    in_day = {'gte': start, 'lt': end}

    def window(field):
        return {f'{field}__gte': start, f'{field}__lt': end}

    active = set(Submission.objects.filter(**window('submitted_at')).values_list('user_id', flat=True))
    active |= set(TestProgress.objects.filter(**window('updated_at')).values_list('user_id', flat=True))
    active |= set(PracticeAttempt.objects.filter(**window('updated_at')).values_list('user_id', flat=True))
    attempts = PracticeAttempt.objects.filter(**window('updated_at'))
    return {
        'day': (day or timezone.localdate()),
        'signups': User.objects.filter(date_joined__gte=in_day['gte'], date_joined__lt=in_day['lt']).count(),
        'students': User.objects.filter(is_staff=False).count(),
        'active': len(active),
        'submissions': list(Submission.objects.filter(**window('submitted_at')).values('test__title')
                            .annotate(n=Count('id')).order_by('-n')),
        'practice': attempts.count(),
        'practice_first_try': attempts.filter(correct=True).count(),
        'messages': list(Feedback.objects.filter(**window('created_at')).select_related('user__profile').order_by('created_at')),
    }


def build_report(day=None):
    s = day_stats(day)
    lines = [
        f"Avengers SAT: daily report for {s['day']:%d %B %Y}",
        '',
        f"New students: {s['signups']} (total {s['students']})",
        f"Active students: {s['active']}",
        f"Tests submitted: {sum(r['n'] for r in s['submissions'])}",
    ]
    lines += [f"  - {r['test__title']}: {r['n']}" for r in s['submissions']]
    lines.append(f"Practice questions tried: {s['practice']} ({s['practice_first_try']} right on the first try)")
    lines += ['', f"Support messages: {len(s['messages'])}"]
    for f in s['messages']:
        who = (f.user.profile.display_name + f' (@{f.user.username})') if f.user_id else 'Guest'
        lines += ['', f"[{f.get_category_display()}] {timezone.localtime(f.created_at):%H:%M} · {who}",
                  f"Contact: {f.contact or '-'} · Page: {f.page or '-'}", f.message]
    return '\n'.join(lines)


def split_message(text, limit=TELEGRAM_CHUNK):
    """Split on line breaks into chunks of at most `limit` characters (long lines are cut)."""
    chunks, current = [], ''
    for line in text.split('\n'):
        while len(line) > limit:
            if current:
                chunks.append(current)
                current = ''
            chunks.append(line[:limit])
            line = line[limit:]
        candidate = f'{current}\n{line}' if current else line
        if len(candidate) > limit:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def send_telegram(text):
    """Send `text` to every TELEGRAM_CHAT_ID. Returns (messages_sent, error or None)."""
    token = settings.TELEGRAM_BOT_TOKEN
    chats = [c.strip() for c in str(settings.TELEGRAM_CHAT_ID).split(',') if c.strip()]
    if not token or not chats:
        return 0, 'TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in .env.'
    sent = 0
    for chat in chats:
        for chunk in split_message(text):
            body = json.dumps({'chat_id': chat, 'text': chunk, 'disable_web_page_preview': True}).encode()
            req = urllib.request.Request(f'https://api.telegram.org/bot{token}/sendMessage', data=body,
                                         headers={'Content-Type': 'application/json'})
            try:
                with urllib.request.urlopen(req, timeout=15) as res:
                    res.read()
                sent += 1
            except (urllib.error.URLError, TimeoutError) as exc:
                return sent, f'Telegram error: {exc}'
    return sent, None


def send_digest(day=None):
    return send_telegram(build_report(day))


def unread_count():
    return Feedback.objects.filter(is_read=False).count()


def inbox(filter_=''):
    qs = Feedback.objects.select_related('user__profile')
    if filter_ == 'unread':
        qs = qs.filter(is_read=False)
    return qs, qs.aggregate(unread=Count('id', filter=Q(is_read=False)))['unread']
