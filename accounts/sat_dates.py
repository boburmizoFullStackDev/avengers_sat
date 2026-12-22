"""Official SAT test dates (College Board; the same dates apply in the US and internationally).

Source: https://satsuite.collegeboard.org/sat/dates-deadlines and the 2026-27 international dates flyer.
2027-28 dates are the ones College Board lists as anticipated; check them again when they are confirmed and
add new years here. Students pick their exam day from this list (the dashboard countdown and Edit profile).
"""
import datetime

SAT_DATES = (
    # 2026-27
    datetime.date(2026, 8, 22), datetime.date(2026, 9, 12), datetime.date(2026, 10, 3),
    datetime.date(2026, 11, 7), datetime.date(2026, 12, 5),
    datetime.date(2027, 3, 6), datetime.date(2027, 5, 1), datetime.date(2027, 6, 5),
    # 2027-28 (anticipated)
    datetime.date(2027, 8, 28), datetime.date(2027, 10, 2), datetime.date(2027, 11, 6), datetime.date(2027, 12, 4),
)


def upcoming(today, keep=None):
    """Official dates from today on; `keep` (the student's current date) stays in the list even if it has passed."""
    days = [d for d in SAT_DATES if d >= today]
    if keep and keep not in days:
        days = sorted(days + [keep])
    return days


def choices(today, keep=None):
    """(iso, '6 March 2027') pairs for a <select>."""
    return [(d.isoformat(), f'{d.day} {d:%B %Y}') for d in upcoming(today, keep)]


def options(today, keep=None):
    """The dashboard date menu: one dict per date, with how far away it is."""
    return [{'iso': d.isoformat(), 'day': d.day, 'month': f'{d:%B %Y}', 'weekday': f'{d:%A}',
             'days': (d - today).days} for d in upcoming(today, keep)]
