"""Data charts: scatter, line, bar, histogram, boxplot, dotplot.

scatter   {"points": [[x, y], ...], "x": [0, 10], "y": [0, 50], "grid": 1,
           "fit": "linear" | {"fn": "2x+3"}, "xlabel", "ylabel", "title"}
line      {"series": [{"name": "A", "points": [[x, y], ...]}] | "points": [[x, y], ...],
           "x": [..], "y": [..], "grid", "markers": true, "xlabel", "ylabel", "title"}
bar       {"categories": ["Mon", "Tue"], "values": [3, 5] | "series": [{"name", "values"}],
           "y": [0, 10], "ystep": 2, "xlabel", "ylabel", "title"}
histogram {"edges": [0, 10, 20, 30], "counts": [4, 7, 2], "y": [0, 8], "ystep", "xlabel", "ylabel", "title"}
boxplot   {"x": [0, 50], "step": 5, "boxes": [{"label": "A", "min", "q1", "median", "q3", "max"} | {"label", "data": [...]}],
           "xlabel", "title"}
dotplot   {"x": [0, 10], "step": 1, "values": [1, 2, 2, 3] | "counts": {"2": 3}, "xlabel", "title"}
"""
import math
import statistics

from . import svg
from .functions import FunctionError, compile_fn
from .graph import axes, fn_paths


def _num_list(v):
    return isinstance(v, list) and all(isinstance(a, (int, float)) for a in v)


def _pair(v):
    return isinstance(v, list) and len(v) == 2 and _num_list(v) and v[0] < v[1]


def _xy_list(v):
    return isinstance(v, list) and all(isinstance(p, list) and len(p) == 2 and _num_list(p) for p in v)


def _auto_range(values, zero=False):
    lo, hi = min(values), max(values)
    if zero:
        lo = min(0, lo)
    step = svg.nice_step((hi - lo) or 1, 6)
    return [math.floor(lo / step) * step, (math.floor(hi / step) + 1) * step]


def _title(spec, w):
    return svg.text(w / 2, 10, spec['title'], weight='bold') if spec.get('title') else ''


# ---------- scatter & line ----------

def validate_scatter(spec):
    errors = []
    if not _xy_list(spec.get('points')) or not spec.get('points'):
        errors.append('scatter needs "points": [[x, y], ...].')
    for k in ('x', 'y'):
        if k in spec and not _pair(spec[k]):
            errors.append(f'"{k}" must be [min, max].')
    fit = spec.get('fit')
    if isinstance(fit, dict):
        try:
            compile_fn(fit.get('fn', ''))
        except FunctionError as exc:
            errors.append(str(exc))
    elif fit not in (None, 'linear', False):
        errors.append('"fit" must be "linear" or {"fn": "..."}.')
    return errors


def _plane_for(spec, pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    xr = spec.get('x') or _auto_range(xs, zero=True)
    yr = spec.get('y') or _auto_range(ys, zero=True)
    w, h = spec.get('width', 380), spec.get('height', 300)
    top = 26 if spec.get('title') else 16
    return svg.Plane(xr, yr, w, h, pad=(top, 16, 30, 40)), w, h


def render_scatter(spec, uid):
    pts = spec['points']
    plane, w, h = _plane_for(spec, pts)
    opts = {'grid': spec.get('grid', [svg.nice_step(plane.x1 - plane.x0), svg.nice_step(plane.y1 - plane.y0)]),
            'xlabel': spec.get('xlabel', 'x'), 'ylabel': spec.get('ylabel', 'y'), 'ticks': spec.get('ticks')}
    out = [plane.clip_def(f'clip-{uid}')] + axes(plane, opts, uid)
    fit = spec.get('fit')
    fn = None
    if fit == 'linear' and len(pts) >= 2:
        m, b = _least_squares(pts)
        fn = f'{m!r}*x + ({b!r})'
    elif isinstance(fit, dict):
        fn = fit['fn']
    if fn:
        for d in fn_paths(plane, fn, [plane.x0, plane.x1])[0]:
            out.append(svg.path(d, color=svg.SERIES[1], width=2, clip=f'clip-{uid}'))
    for x, y in pts:
        out.append(svg.dot(*plane.pt(x, y), r=3.6, color=svg.SERIES[0]))
    return svg.svg_open(w, h, 'Scatterplot') + _title(spec, w) + ''.join(out) + '</svg>'


def _least_squares(pts):
    n = len(pts)
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    sxx = sum((p[0] - mx) ** 2 for p in pts) or 1
    m = sum((p[0] - mx) * (p[1] - my) for p in pts) / sxx
    return round(m, 6), round(my - m * mx, 6)


def _series(spec):
    if 'series' in spec:
        return spec['series']
    return [{'name': '', 'points': spec.get('points', [])}]


def validate_line(spec):
    errors = []
    series = _series(spec)
    if not isinstance(series, list) or not series:
        return ['line needs "points" or "series".']
    for i, s in enumerate(series):
        if not isinstance(s, dict) or not _xy_list(s.get('points')) or len(s.get('points', [])) < 2:
            errors.append(f'series[{i}] needs at least two points [[x, y], ...].')
    for k in ('x', 'y'):
        if k in spec and not _pair(spec[k]):
            errors.append(f'"{k}" must be [min, max].')
    return errors


def render_line(spec, uid):
    series = _series(spec)
    allpts = [p for s in series for p in s['points']]
    plane, w, h = _plane_for(spec, allpts)
    opts = {'grid': spec.get('grid', [svg.nice_step(plane.x1 - plane.x0), svg.nice_step(plane.y1 - plane.y0)]),
            'xlabel': spec.get('xlabel', 'x'), 'ylabel': spec.get('ylabel', 'y'), 'ticks': spec.get('ticks')}
    out = axes(plane, opts, uid)
    legend = []
    for i, s in enumerate(series):
        color = svg.SERIES[i % len(svg.SERIES)]
        pts = sorted(s['points'])
        d = 'M' + ' L'.join(f'{svg.num(plane.px(x))},{svg.num(plane.py(y))}' for x, y in pts)
        out.append(svg.path(d, color=color, width=2.2, dashed=s.get('dashed', False)))
        if spec.get('markers', True):
            out.extend(svg.dot(*plane.pt(x, y), r=3.4, color=color) for x, y in pts)
        if s.get('name'):
            legend.append((s['name'], color))
    return svg.svg_open(w, h, 'Line graph') + _title(spec, w) + ''.join(out) + _legend(legend, plane) + '</svg>'


def _legend(items, plane):
    out, y = [], plane.top + 6
    for name, color in items:
        x = plane.left + plane.w - 110
        out.append(f"<rect x='{svg.num(x)}' y='{svg.num(y - 5)}' width='12' height='10' fill='{color}'/>")
        out.append(svg.text(x + 16, y, name, anchor='start', size=12))
        y += 16
    return ''.join(out)


# ---------- bar & histogram ----------

def validate_bar(spec):
    cats = spec.get('categories')
    if not isinstance(cats, list) or not cats:
        return ['bar needs "categories": [...].']
    series = spec.get('series') or [{'values': spec.get('values')}]
    errors = []
    for i, s in enumerate(series):
        vals = s.get('values') if isinstance(s, dict) else None
        if not _num_list(vals) or len(vals) != len(cats):
            errors.append(f'series[{i}].values must be {len(cats)} numbers (one per category).')
    if 'y' in spec and not _pair(spec['y']):
        errors.append('"y" must be [min, max].')
    return errors


def _value_axis(spec, values, w, h):
    yr = spec.get('y') or [0, _auto_range(values, zero=True)[1]]
    top = 26 if spec.get('title') else 16
    left = 48 if spec.get('ylabel') else 40
    plane = svg.Plane([0, 1], yr, w, h, pad=(top, 14, 44, left))
    step = spec.get('ystep') or svg.nice_step(plane.y1 - plane.y0, 5)
    out = []
    for v in svg.ticks(plane.y0, plane.y1, step):
        y = plane.py(v)
        out.append(svg.line(plane.left, y, plane.left + plane.w, y, svg.GRID, 1))
        out.append(svg.text(plane.left - 6, y, svg.tick_label(v), anchor='end', size=11, color=svg.AXIS))
    out.append(svg.line(plane.left, plane.top, plane.left, plane.top + plane.h, svg.AXIS, 1.4))
    out.append(svg.line(plane.left, plane.py(max(plane.y0, 0)), plane.left + plane.w, plane.py(max(plane.y0, 0)), svg.AXIS, 1.4))
    if spec.get('ylabel'):
        out.append(svg.text(12, plane.top + plane.h / 2, spec['ylabel'], rotate=-90, size=12))
    if spec.get('xlabel'):
        out.append(svg.text(plane.left + plane.w / 2, h - 8, spec['xlabel'], size=12))
    return plane, out


def render_bar(spec, uid):
    cats = spec['categories']
    series = spec.get('series') or [{'name': '', 'values': spec['values']}]
    w, h = spec.get('width', 380), spec.get('height', 280)
    plane, out = _value_axis(spec, [v for s in series for v in s['values']], w, h)
    slot = plane.w / len(cats)
    bw = slot * 0.7 / len(series)
    base = plane.py(max(plane.y0, 0))
    for ci, cat in enumerate(cats):
        x0 = plane.left + slot * ci + slot * 0.15
        for si, s in enumerate(series):
            v = s['values'][ci]
            y = plane.py(v)
            out.append(f"<rect x='{svg.num(x0 + si * bw)}' y='{svg.num(min(y, base))}' width='{svg.num(bw - 1)}' "
                       f"height='{svg.num(abs(base - y))}' fill='{svg.SERIES[si % len(svg.SERIES)]}' fill-opacity='0.85'/>")
        out.append(svg.text(plane.left + slot * (ci + 0.5), plane.top + plane.h + 13, cat, size=11))
    legend = [(s['name'], svg.SERIES[i % len(svg.SERIES)]) for i, s in enumerate(series) if s.get('name')]
    return svg.svg_open(w, h, 'Bar graph') + _title(spec, w) + ''.join(out) + _legend(legend, plane) + '</svg>'


def validate_histogram(spec):
    edges, counts = spec.get('edges'), spec.get('counts')
    if not _num_list(edges) or len(edges) < 2 or sorted(edges) != edges:
        return ['histogram needs increasing "edges": [e0, e1, ...].']
    if not _num_list(counts) or len(counts) != len(edges) - 1:
        return [f'histogram needs {len(edges) - 1} "counts" (one per bin).']
    return []


def render_histogram(spec, uid):
    edges, counts = spec['edges'], spec['counts']
    w, h = spec.get('width', 380), spec.get('height', 280)
    plane, out = _value_axis(spec, counts, w, h)
    span = edges[-1] - edges[0]
    for i, c in enumerate(counts):
        x0 = plane.left + (edges[i] - edges[0]) / span * plane.w
        x1 = plane.left + (edges[i + 1] - edges[0]) / span * plane.w
        y = plane.py(c)
        out.append(f"<rect x='{svg.num(x0)}' y='{svg.num(y)}' width='{svg.num(x1 - x0)}' "
                   f"height='{svg.num(plane.py(max(plane.y0, 0)) - y)}' fill='{svg.FILL[0]}' stroke='{svg.SERIES[0]}' stroke-width='1.2'/>")
    for e in edges:
        x = plane.left + (e - edges[0]) / span * plane.w
        out.append(svg.text(x, plane.top + plane.h + 13, svg.tick_label(e), size=11))
    return svg.svg_open(w, h, 'Histogram') + _title(spec, w) + ''.join(out) + '</svg>'


# ---------- boxplot & dotplot ----------

def _five(box):
    if 'data' in box:
        data = sorted(box['data'])
        n = len(data)
        lower, upper = data[: n // 2], data[(n + 1) // 2:]
        return [data[0], statistics.median(lower or data), statistics.median(data), statistics.median(upper or data), data[-1]]
    return [box['min'], box['q1'], box['median'], box['q3'], box['max']]


def validate_boxplot(spec):
    boxes = spec.get('boxes')
    if not isinstance(boxes, list) or not boxes:
        return ['boxplot needs "boxes": [...].']
    errors = []
    for i, b in enumerate(boxes):
        try:
            five = _five(b)
            if not all(isinstance(v, (int, float)) for v in five) or five != sorted(five):
                errors.append(f'boxes[{i}]: min ≤ q1 ≤ median ≤ q3 ≤ max is required.')
        except (KeyError, TypeError, statistics.StatisticsError):
            errors.append(f'boxes[{i}] needs min, q1, median, q3, max (or "data").')
    if 'x' in spec and not _pair(spec['x']):
        errors.append('"x" must be [min, max].')
    return errors


def _number_axis(spec, values, w, y, plane_pad=30):
    xr = spec.get('x') or _auto_range(values)
    plane = svg.Plane(xr, [0, 1], w, 100, pad=(0, plane_pad, 0, plane_pad))
    step = spec.get('step') or svg.nice_step(plane.x1 - plane.x0, 10)
    out = [svg.line(plane.left, y, plane.left + plane.w, y, svg.AXIS, 1.4)]
    for v in svg.ticks(plane.x0, plane.x1, step):
        x = plane.px(v)
        out.append(svg.line(x, y - 4, x, y + 4, svg.AXIS, 1.2))
        out.append(svg.text(x, y + 15, svg.tick_label(v), size=11, color=svg.AXIS))
    return plane, out


def render_boxplot(spec, uid):
    boxes = spec['boxes']
    w = spec.get('width', 400)
    top = 26 if spec.get('title') else 10
    row = 46
    h = top + row * len(boxes) + 44
    label_pad = 60 if any(b.get('label') for b in boxes) else 24
    plane, out = _number_axis(spec, [v for b in boxes for v in _five(b)], w, top + row * len(boxes) + 8, label_pad)
    for i, b in enumerate(boxes):
        lo, q1, med, q3, hi = _five(b)
        cy = top + row * i + row / 2
        x = plane.px
        out.append(svg.line(x(lo), cy, x(q1), cy, svg.INK, 1.5))
        out.append(svg.line(x(q3), cy, x(hi), cy, svg.INK, 1.5))
        out.append(svg.line(x(lo), cy - 9, x(lo), cy + 9, svg.INK, 1.5))
        out.append(svg.line(x(hi), cy - 9, x(hi), cy + 9, svg.INK, 1.5))
        out.append(f"<rect x='{svg.num(x(q1))}' y='{svg.num(cy - 14)}' width='{svg.num(x(q3) - x(q1))}' height='28' "
                   f"fill='{svg.FILL[i % len(svg.FILL)]}' fill-opacity='0.5' stroke='{svg.INK}' stroke-width='1.5'/>")
        out.append(svg.line(x(med), cy - 14, x(med), cy + 14, svg.INK, 2.2))
        if b.get('label'):
            out.append(svg.text(8, cy, b['label'], anchor='start', size=12, weight='bold'))
    if spec.get('xlabel'):
        out.append(svg.text(w / 2, h - 8, spec['xlabel'], size=12))
    return svg.svg_open(w, h, 'Box plot') + _title(spec, w) + ''.join(out) + '</svg>'


def _dot_counts(spec):
    if 'counts' in spec:
        return {float(k): int(v) for k, v in spec['counts'].items()}
    counts = {}
    for v in spec['values']:
        counts[float(v)] = counts.get(float(v), 0) + 1
    return counts


def validate_dotplot(spec):
    if 'counts' in spec:
        try:
            _dot_counts(spec)
        except (TypeError, ValueError, AttributeError):
            return ['dotplot "counts" must be {"value": count}.']
    elif not _num_list(spec.get('values')) or not spec.get('values'):
        return ['dotplot needs "values": [...] or "counts": {...}.']
    if 'x' in spec and not _pair(spec['x']):
        return ['"x" must be [min, max].']
    return []


def render_dotplot(spec, uid):
    counts = _dot_counts(spec)
    w = spec.get('width', 400)
    top = 26 if spec.get('title') else 10
    r = 6
    h = top + max(counts.values() or [1]) * (2 * r + 2) + 50
    axis_y = h - 36
    plane, out = _number_axis(spec, list(counts), w, axis_y)
    for v, n in counts.items():
        for k in range(n):
            out.append(svg.circle(plane.px(v), axis_y - r - 3 - k * (2 * r + 2), r, stroke=svg.SERIES[0], fill=svg.SERIES[0]))
    if spec.get('xlabel'):
        out.append(svg.text(w / 2, h - 8, spec['xlabel'], size=12))
    return svg.svg_open(w, h, 'Dot plot') + _title(spec, w) + ''.join(out) + '</svg>'
