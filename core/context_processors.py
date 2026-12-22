from django.utils import timezone


def season(request):
    """`new_year`: snow and New Year stickers from 1 December to 15 January (Tashkent days);
    `new_year_label`: the year being welcomed (2027 in December 2026 and in early January 2027)."""
    today = timezone.localdate()
    return {
        'new_year': (today.month == 12) or (today.month == 1 and today.day <= 15),
        'new_year_label': today.year + 1 if today.month == 12 else today.year,
    }
