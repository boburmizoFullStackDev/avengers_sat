from django.utils import timezone


def season(request):
    """`new_year`: snow and New Year stickers from 1 December to 15 January (Tashkent days)."""
    today = timezone.localdate()
    return {'new_year': (today.month == 12) or (today.month == 1 and today.day <= 15)}
