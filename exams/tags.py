"""The one global template tag library (registered as `tags` in settings): {% load tags %}."""
from django import template

from .figures import render_figure as _render_figure
from .richtext import rich as _rich

register = template.Library()


@register.filter
def render_figure(spec):
    """{{ question.figure|render_figure }} -> inline SVG / table, or '' when there is no figure."""
    return _render_figure(spec)


@register.filter
def rich(text):
    """{{ question.text|rich }} -> escaped text with <u>, <b>, <i> and \\$ working."""
    return _rich(text)


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.filter
def duration(seconds):
    """3725 -> '1:02:05', 125 -> '2:05'."""
    try:
        s = int(seconds)
    except (TypeError, ValueError):
        return '—'
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m}:{s:02d}'


@register.filter
def percent(part, whole):
    try:
        return round(100 * part / whole) if whole else 0
    except (TypeError, ValueError):
        return 0
