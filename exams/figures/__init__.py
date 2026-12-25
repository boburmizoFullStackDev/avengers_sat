"""Figures are drawn, never images: a JSON spec -> inline SVG (or an HTML table), rendered on the server.

    render_figure(spec)  -> SafeString (an error box for an invalid spec, never an exception)
    validate_figure(spec) -> [error, ...]

See docs/TECHNICAL.md ("Figure specs") for every type and its fields.
"""
import hashlib
import json

from django.utils.html import format_html
from django.utils.safestring import mark_safe

from . import charts, graph, shapes

TYPES = {
    'graph': (graph.validate, graph.render),
    'scatter': (charts.validate_scatter, charts.render_scatter),
    'line': (charts.validate_line, charts.render_line),
    'bar': (charts.validate_bar, charts.render_bar),
    'histogram': (charts.validate_histogram, charts.render_histogram),
    'boxplot': (charts.validate_boxplot, charts.render_boxplot),
    'dotplot': (charts.validate_dotplot, charts.render_dotplot),
    'table': (shapes.validate_table, shapes.render_table),
    'numberline': (shapes.validate_numberline, shapes.render_numberline),
    'geometry': (shapes.validate_geometry, shapes.render_geometry),
}


def _validate_group(spec):
    parts = spec.get('figures')
    if not isinstance(parts, list) or len(parts) < 2:
        return ['group needs "figures": two or more figure specs.']
    if any(isinstance(p, dict) and p.get('type') == 'group' for p in parts):
        return ['a group cannot contain a group.']
    return [f'figures[{i}]: {e}' for i, p in enumerate(parts) for e in (validate_figure(p) if p else ['empty'])]


def _render_group(spec, uid):
    parts = (f"<div class='fig-{p['type']}'>{TYPES[p['type']][1](p, _uid(p))}</div>" for p in spec['figures'])
    return ''.join(parts)


TYPES['group'] = (_validate_group, _render_group)


def validate_figure(spec):
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return ['A figure must be a JSON object.']
    kind = spec.get('type')
    if kind not in TYPES:
        return [f'Unknown figure type {kind!r}. Use one of: {", ".join(TYPES)}.']
    for k in ('width', 'height'):
        if k in spec and not (isinstance(spec[k], (int, float)) and 60 <= spec[k] <= 1200):
            return [f'"{k}" must be a number between 60 and 1200.']
    try:
        return TYPES[kind][0](spec)
    except Exception as exc:  # a malformed spec must not crash validation
        return [f'{kind}: invalid spec ({exc.__class__.__name__}: {exc}).']


def _uid(spec):
    return hashlib.md5(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:8]


def render_figure(spec, css_class='figure-wrap'):
    if not spec:
        return ''
    errors = validate_figure(spec)
    if errors:
        return format_html("<div class='alert alert-warning small'>Figure error: {}</div>", errors[0])
    try:
        body = TYPES[spec['type']][1](spec, _uid(spec))
    except Exception as exc:
        return format_html("<div class='alert alert-warning small'>Figure error: {}</div>", exc)
    return mark_safe(f"<div class='{css_class} fig-{spec['type']}'>{body}</div>")
