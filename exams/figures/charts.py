"""Data charts: scatter, line, bar, histogram, boxplot, dotplot.

scatter   {"points": [[x, y], ...], "x": [0, 10], "y": [0, 50], "grid": 1,
           "fit": "linear" | {"fn": "2x+3"}, "xlabel", "ylabel", "title"}
line      {"series": [{"name": "A", "points": [[x, y], ...]}] | "points": [[x, y], ...],
           "x": [..], "xstep": 1, "x_reverse": false, "y": [..], "ystep": 2, "markers": true,
           "xnames": ["Mon", "Tue"] (names instead of the numbers on the x-axis),
           "notes": [{"at": [x, y], "text": "(2003, 40)", "dx", "dy"}], "xlabel", "ylabel", "title"}
bar       {"categories": ["Mon", "Tue"], "values": [3, 5] | "series": [{"name", "values", "marks": ["*", ""]}],
           "stacked": false, "horizontal": false, "value_labels": "%",
           "refline": {"value": 100, "label": "baseline"},
           "y": [0, 10], "ystep": 2, "xlabel", "ylabel", "title"}
histogram {"edges": [0, 10, 20, 30], "counts": [4, 7, 2], "y": [0, 8], "ystep", "xlabel", "ylabel", "title"}
boxplot   {"x": [0, 50], "step": 5, "boxes": [{"label": "A", "min", "q1", "median", "q3", "max"} | {"label", "data": [...]}],
           "xlabel", "title"}
dotplot   {"x": [0, 10], "step": 1, "values": [1, 2, 2, 3] | "counts": {"2": 3}, "xlabel", "title"}

line, bar and histogram are framed charts in the Bluebook style: titles, axis names and category names wrap by
themselves ("\\n" forces a break), the legend is a box under the chart, and "height" is the height of the plot area.
For a horizontal bar chart "xlabel" names the category axis and "ylabel" the value axis.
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
    return svg.text(w / 2, 10, spec['title'], size=15) if spec.get('title') else ''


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
            out.append(svg.path(d, color=svg.INK, width=2, clip=f'clip-{uid}'))
    for x, y in pts:
        out.append(svg.dot(*plane.pt(x, y), r=3.6))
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


def _is_step(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


def _check_common(spec):
    errors = [f'"{k}" must be [min, max].' for k in ('x', 'y') if k in spec and not _pair(spec[k])]
    errors += [f'"{k}" must be a positive number.' for k in ('xstep', 'ystep') if k in spec and not _is_step(spec[k])]
    return errors


def _outside(spec, values):
    """Data above or below the axis would be drawn outside the chart."""
    if _pair(spec.get('y')) and any(not spec['y'][0] <= v <= spec['y'][1] for v in values):
        return [f'some values are outside "y" {spec["y"]}.']
    return []


def validate_line(spec):
    series = _series(spec)
    if not isinstance(series, list) or not series:
        return ['line needs "points" or "series".']
    errors = []
    for i, s in enumerate(series):
        if not isinstance(s, dict) or not _xy_list(s.get('points')) or len(s.get('points', [])) < 2:
            errors.append(f'series[{i}] needs at least two points [[x, y], ...].')
    errors += _check_common(spec)
    if not errors and 'xnames' in spec:
        n = len({p[0] for s in series for p in s['points']})
        if not isinstance(spec['xnames'], list) or len(spec['xnames']) != n:
            errors.append(f'"xnames" must have {n} names (one per x value).')
    return errors or _outside(spec, [p[1] for s in series for p in s['points']])


# ---------- framed charts (line, bar, histogram) ----------

TITLE, LABEL, TICK = 17, 15, 14          # font sizes
LINE_H = 19
TURN = 200                               # slot of number names: never wrapped, turned when crowded


def _axis_format(step):
    """Number text for a value axis: the same decimals on every tick, "0" for zero, commas in thousands."""
    decimals = 0
    while decimals < 4 and abs(round(step, decimals) - step) > 1e-9:
        decimals += 1

    def fmt(v):
        return '0' if abs(v) < 1e-9 else f'{v:,.{decimals}f}'.replace('-', '\u2212')
    return fmt


class Frame:
    """Everything around the plot area: title, value axis with grid lines, axis names and the legend box."""

    def __init__(self, spec, values, categories=(), horizontal=False, note=''):
        self.spec, self.horizontal = spec, horizontal
        self.width = spec.get('width', 460)
        plot_h = spec.get('height', 240)
        lo, hi = spec.get('y') or [min(0, *values), _auto_range(values, zero=True)[1]]
        self.lo, self.hi = float(lo), float(hi)
        self.step = spec.get('ystep') or svg.nice_step(hi - lo, 6)
        self.fmt = _axis_format(self.step)
        self.ticks = svg.ticks(self.lo, self.hi, self.step)
        side, below = (spec.get('xlabel'), spec.get('ylabel')) if horizontal else (spec.get('ylabel'), spec.get('xlabel'))

        self.side = svg.wrap(side, plot_h + 30, LABEL) if side else []
        names = categories if horizontal else [self.fmt(v) for v in self.ticks]
        self.left = 10 + LINE_H * len(self.side) + max((svg.text_width(n, TICK) for n in names), default=0) + 14
        self.note = svg.wrap(note, 80, TICK) if note else []
        self.right = 16 + max((svg.text_width(n, TICK) + 4 for n in self.note), default=0)
        self.w = self.width - self.left - self.right
        self.title = svg.wrap_even(spec['title'], self.width - 24, TITLE) if spec.get('title') else []
        self.top = 14 + 22 * len(self.title)
        self.h = plot_h
        self.bottom = self.top + self.h
        self.below = svg.wrap(below, self.w + 40, LABEL) if below else []
        self.out = []

    def y(self, v):
        return self.top + (self.hi - v) / (self.hi - self.lo) * self.h

    def x_value(self, v):
        """Position of a value on a horizontal chart."""
        return self.left + (v - self.lo) / (self.hi - self.lo) * self.w

    def base(self):
        return min(max(0.0, self.lo), self.hi)

    def grid(self):
        for v in self.ticks:
            if self.horizontal:
                x = self.x_value(v)
                self.out.append(svg.line(x, self.top, x, self.bottom + 5, svg.GRID, svg.GRID_WIDTH))
                self.out.append(svg.text(x, self.bottom + 16, self.fmt(v), size=TICK))
            else:
                y = self.y(v)
                self.out.append(svg.line(self.left - 5, y, self.left + self.w, y, svg.GRID, svg.GRID_WIDTH))
                self.out.append(svg.text(self.left - 9, y + 1, self.fmt(v), anchor='end', size=TICK))

    def axes(self):
        self.out.append(svg.line(self.left, self.top, self.left, self.bottom, svg.AXIS, 1.1))
        y = self.bottom if self.horizontal else self.y(self.base())
        self.out.append(svg.line(self.left, y, self.left + self.w, y, svg.AXIS, 1.1))

    def names_below(self, items, slot):
        """Names under the axis at [(x, text)], wrapped to the slot width. Returns the lowest y used.

        Numbers that would touch each other (e.g. many years) are turned by 45 degrees.
        """
        gaps = [b[0] - a[0] for a, b in zip(sorted(items), sorted(items)[1:])]
        widest = max((svg.text_width(t, TICK) for _, t in items), default=0)
        if slot == TURN and gaps and min(gaps) < widest + 5:
            for x, t in items:
                self.out.append(svg.text(x + 4, self.bottom + 12, t, anchor='end', size=TICK, rotate=-45))
            return self.bottom + 12 + widest * .72
        rows = [(x, svg.wrap(t, slot, TICK)) for x, t in items]
        for x, lines in rows:
            for i, t in enumerate(lines):
                self.out.append(svg.text(x, self.bottom + 16 + i * 17, t, size=TICK))
        return self.bottom + 16 + 17 * (max((len(r[1]) for r in rows), default=1) - 1)

    def finish(self, label, names_end, legend=()):
        """legend: [(name, function(x, y) -> svg of a sample 44 px wide)]"""
        out = [svg.text(self.left + self.w / 2, 14 + i * 22, t, size=TITLE) for i, t in enumerate(self.title)]
        if self.title:  # a long title is centred on the picture instead of the plot
            widest = max(svg.text_width(t, TITLE) for t in self.title)
            if self.left + self.w / 2 + widest / 2 > self.width - 6 or self.left + self.w / 2 - widest / 2 < 6:
                out = [svg.text(self.width / 2, 14 + i * 22, t, size=TITLE) for i, t in enumerate(self.title)]
        mid = self.top + self.h / 2
        out += [svg.text(14 + i * LINE_H, mid, t, size=LABEL, rotate=-90) for i, t in enumerate(self.side)]
        y = names_end + 8
        for t in self.below:
            y += LINE_H
            out.append(svg.text(self.left + self.w / 2, y, t, size=LABEL))
        y += 10
        if legend:
            row, sample = 25, legend[0][2]
            box_w = 10 + sample + 10 + max(svg.text_width(n, LABEL) for n, _, _ in legend) + 12
            box_h = row * len(legend) + 10
            x0 = min(max(self.left + self.w / 2 - box_w / 2, 2), max(self.width - box_w - 2, 2))
            y += 8
            out.append(f"<rect x='{svg.num(x0)}' y='{svg.num(y)}' width='{svg.num(box_w)}' height='{box_h}' "
                       f"fill='#fff' stroke='{svg.INK}' stroke-width='1'/>")
            for i, (name, draw, _) in enumerate(legend):
                cy = y + 5 + row * (i + .5)
                out.append(draw(x0 + 10, cy))
                out.append(svg.text(x0 + 20 + sample, cy + 1, name, anchor='start', size=LABEL))
            y += box_h
        return svg.svg_open(self.width, round(y + 6), label) + ''.join(self.out) + ''.join(out) + '</svg>'


# Dash, line colour, line width and marker of each series, in the order the official charts use them.
LINE_STYLES = [('', '#1a1a1a', 2.2, 'triangle'), ('9 6', '#1a1a1a', 2, 'square'),
               ('2.5 4', '#1a1a1a', 2.2, 'circle'), ('', '#a3a5a8', 3, 'star')]


def _marker(kind, x, y):
    n = svg.num
    if kind == 'triangle':
        return f"<path d='M{n(x)},{n(y - 7)} L{n(x + 6.5)},{n(y + 4.8)} L{n(x - 6.5)},{n(y + 4.8)} Z' fill='{svg.INK}'/>"
    if kind == 'square':
        return (f"<rect x='{n(x - 5)}' y='{n(y - 5)}' width='10' height='10' fill='#c4c6c8' stroke='{svg.INK}' "
                f"stroke-width='1.4'/>")
    if kind == 'star':
        a, b = 8, 2.4
        pts = [(0, -a), (b, -b), (a, 0), (b, b), (0, a), (-b, b), (-a, 0), (-b, -b)]
        return (f"<path d='M{' L'.join(f'{n(x + dx)},{n(y + dy)}' for dx, dy in pts)} Z' fill='#8a8c8e' "
                f"stroke='{svg.INK}' stroke-width='1.2'/>")
    fill = svg.INK if kind == 'dot' else '#fff'
    return f"<circle cx='{n(x)}' cy='{n(y)}' r='{4.5 if kind == 'dot' else 5.2}' fill='{fill}' stroke='{svg.INK}' stroke-width='1.4'/>"


def _stroke(d, dash, color, width):
    dashed = f" stroke-dasharray='{dash}'" if dash else ''
    return f"<path d='{d}' fill='none' stroke='{color}' stroke-width='{width}' stroke-linejoin='round'{dashed}/>"


def render_line(spec, uid):
    series = _series(spec)
    pts = [p for s in series for p in s['points']]
    frame = Frame(spec, [p[1] for p in pts])
    xs = sorted({p[0] for p in pts})
    x0, x1 = spec.get('x') or [xs[0], xs[-1]]
    ticks = svg.ticks(x0, x1, spec['xstep']) if spec.get('xstep') else xs
    pad = min(frame.w / (2 * max(len(ticks), 2)), 34)

    def px(v):
        t = (v - x0) / (x1 - x0)
        return frame.left + pad + (1 - t if spec.get('x_reverse') else t) * (frame.w - 2 * pad)

    frame.grid()
    for v in ticks:
        frame.out.append(svg.line(px(v), frame.top, px(v), frame.bottom + 5, svg.GRID, svg.GRID_WIDTH))
    frame.axes()
    names = spec.get('xnames') or [svg.tick_label(v) for v in ticks]
    end = frame.names_below([(px(v), t) for v, t in zip(ticks, names)], TURN)
    legend, marks = [], []
    show = spec.get('markers', True)
    for i, s in enumerate(series):
        dash, color, width, kind = LINE_STYLES[i % len(LINE_STYLES)]
        if len(series) == 1:
            kind = 'dot'
        if s.get('dashed') is not None:
            dash = '9 6' if s['dashed'] else ''
        line = [(px(x), frame.y(y)) for x, y in sorted(s['points'])]
        frame.out.append(_stroke('M' + ' L'.join(f'{svg.num(a)},{svg.num(b)}' for a, b in line), dash, color, width))
        if show:
            marks += [_marker(kind, a, b) for a, b in line]
        if s.get('name'):
            def sample(x, y, dash=dash, color=color, width=width, kind=kind):
                return (_stroke(f'M{svg.num(x)},{svg.num(y)} H{svg.num(x + 50)}', dash, color, width)
                        + (_marker(kind, x + 25, y) if show else ''))
            legend.append((s['name'], sample, 50))
    frame.out += marks
    for n in spec.get('notes', []):
        frame.out.append(svg.text(px(n['at'][0]) + n.get('dx', 8), frame.y(n['at'][1]) + n.get('dy', -10), n['text'],
                                  anchor='start', size=TICK, halo=True))
    return frame.finish('Line graph', end, legend)


def _bar_series(spec):
    return spec.get('series') or [{'values': spec.get('values')}]


def validate_bar(spec):
    cats = spec.get('categories')
    if not isinstance(cats, list) or not cats:
        return ['bar needs "categories": [...].']
    errors = []
    series = _bar_series(spec)
    for i, s in enumerate(series):
        vals = s.get('values') if isinstance(s, dict) else None
        if not _num_list(vals) or len(vals) != len(cats):
            errors.append(f'series[{i}].values must be {len(cats)} numbers (one per category).')
        elif 'marks' in s and (not isinstance(s['marks'], list) or len(s['marks']) != len(cats)):
            errors.append(f'series[{i}].marks must be {len(cats)} texts (one per category).')
    errors += _check_common(spec)
    ref = spec.get('refline')
    if ref is not None and not (isinstance(ref, dict) and isinstance(ref.get('value'), (int, float))):
        errors.append('"refline" must be {"value": number, "label": "..."}.')
    elif ref is not None and spec.get('horizontal'):
        errors.append('"refline" is only for vertical bars.')
    if errors:
        return errors
    if spec.get('stacked'):
        if any(v < 0 for s in series for v in s['values']):
            return ['a stacked bar chart cannot have negative values.']
        return _outside(spec, _totals(series))
    return _outside(spec, [v for s in series for v in s['values']])


def _totals(series):
    return [sum(column) for column in zip(*(s['values'] for s in series))]


def _rect(x, y, w, h, fill):
    return (f"<rect x='{svg.num(x)}' y='{svg.num(y)}' width='{svg.num(w)}' height='{svg.num(h)}' fill='{fill}' "
            f"stroke='{svg.INK}' stroke-width='1'/>")


def render_bar(spec, uid):
    cats, series = [str(c) for c in spec['categories']], _bar_series(spec)
    stacked, horizontal = bool(spec.get('stacked')), bool(spec.get('horizontal'))
    ref = spec.get('refline') or {}
    values = _totals(series) if stacked else [v for s in series for v in s['values']]
    frame = Frame(spec, values, cats, horizontal, ref.get('label', ''))
    # A single series is light grey; with several, the first is dark so the pairs stand apart.
    fills = [svg.BARS[1]] if len(series) == 1 else svg.BARS
    frame.grid()
    bars, over = [], []
    slot = (frame.h if horizontal else frame.w) / len(cats)
    per_slot = 1 if stacked else len(series)
    size = slot * {1: .56, 2: .68, 3: .76}.get(per_slot, .82) / per_slot
    for ci in range(len(cats)):
        start = (frame.top if horizontal else frame.left) + slot * ci + (slot - size * per_slot) / 2
        level = frame.base()
        for si, s in enumerate(series):
            v = s['values'][ci]
            lo, hi = (level, level + v) if stacked else (frame.base(), v)
            level = hi if stacked else level
            pos = start if stacked else start + si * size
            fill = fills[si % len(fills)]
            if horizontal:
                a, b = sorted((frame.x_value(lo), frame.x_value(hi)))
                box = (a, pos, b - a, size)
            else:
                a, b = sorted((frame.y(lo), frame.y(hi)))
                box = (pos, a, size, b - a)
            bars.append(_rect(*box, fill))
            if spec.get('value_labels') is not None and spec.get('value_labels') is not False:
                unit = spec['value_labels'] if isinstance(spec['value_labels'], str) else ''
                over.append(svg.text(box[0] + box[2] / 2, box[1] + box[3] / 2 + 1, f'{svg.tick_label(v)}{unit}', size=TICK,
                                     color='#fff' if fill in (svg.BARS[0], svg.BARS[4]) else svg.INK))
            if s.get('marks') and s['marks'][ci]:
                over.append(svg.text(box[0] + box[2] / 2, box[1] - 7, s['marks'][ci], size=20, halo=True))
    frame.out += bars
    frame.axes()
    if ref:
        y = frame.y(ref['value'])
        frame.out.append(svg.line(frame.left, y, frame.left + frame.w, y, '#fff', 3.6))
        frame.out.append(svg.line(frame.left, y, frame.left + frame.w, y, svg.INK, 1.8, dashed=True))
        first = y - (len(frame.note) - 1) * 8
        over += [svg.text(frame.left + frame.w + 6, first + i * 16, t, anchor='start', size=TICK)
                 for i, t in enumerate(frame.note)]
    frame.out += over
    if horizontal:
        for ci, cat in enumerate(cats):
            frame.out.append(svg.text(frame.left - 9, frame.top + slot * (ci + .5) + 1, cat, anchor='end', size=TICK))
        end = frame.bottom + 16
    else:
        end = frame.names_below([(frame.left + slot * (ci + .5), c) for ci, c in enumerate(cats)], slot - 8)
    legend = [(s['name'], lambda x, y, fill=fills[i % len(fills)]: _rect(x, y - 7, 14, 14, fill), 14)
              for i, s in enumerate(series) if s.get('name')]
    return frame.finish('Bar graph', end, legend)


def validate_histogram(spec):
    edges, counts = spec.get('edges'), spec.get('counts')
    if not _num_list(edges) or len(edges) < 2 or sorted(edges) != edges:
        return ['histogram needs increasing "edges": [e0, e1, ...].']
    if not _num_list(counts) or len(counts) != len(edges) - 1:
        return [f'histogram needs {len(edges) - 1} "counts" (one per bin).']
    return _check_common(spec) or _outside(spec, counts)


def render_histogram(spec, uid):
    edges, counts = spec['edges'], spec['counts']
    frame = Frame(spec, counts)
    pad = 14

    def px(v):
        return frame.left + pad + (v - edges[0]) / (edges[-1] - edges[0]) * (frame.w - 2 * pad)

    frame.grid()
    for a, b, c in zip(edges, edges[1:], counts):
        frame.out.append(_rect(px(a), frame.y(c), px(b) - px(a), frame.y(frame.base()) - frame.y(c), svg.BARS[1]))
    frame.axes()
    end = frame.names_below([(px(e), svg.tick_label(e)) for e in edges], TURN)
    return frame.finish('Histogram', end)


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
        out.append(svg.text(x, y + 15, svg.tick_label(v), size=13, color=svg.AXIS))
    return plane, out


def render_boxplot(spec, uid):
    boxes = spec['boxes']
    w = spec.get('width', 400)
    top = 26 if spec.get('title') else 10
    row = 46
    h = top + row * len(boxes) + (54 if spec.get('xlabel') else 38)
    label_pad = max([24] + [svg.text_width(b['label'], 14) + 26 for b in boxes if b.get('label')])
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
                   f"fill='none' stroke='{svg.INK}' stroke-width='1.5'/>")
        out.append(svg.line(x(med), cy - 14, x(med), cy + 14, svg.INK, 2.2))
        if b.get('label'):
            out.append(svg.text(8, cy, b['label'], anchor='start', size=14))
    if spec.get('xlabel'):
        out.append(svg.text(w / 2, h - 8, spec['xlabel'], size=14))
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
    axis_y = top + max(counts.values() or [1]) * (2 * r + 2) + 14
    h = axis_y + (48 if spec.get('xlabel') else 32)
    plane, out = _number_axis(spec, list(counts), w, axis_y)
    for v, n in counts.items():
        for k in range(n):
            out.append(svg.circle(plane.px(v), axis_y - r - 3 - k * (2 * r + 2), r, stroke=svg.SERIES[0], fill=svg.SERIES[0]))
    if spec.get('xlabel'):
        out.append(svg.text(w / 2, h - 8, spec['xlabel'], size=14))
    return svg.svg_open(w, h, 'Dot plot') + _title(spec, w) + ''.join(out) + '</svg>'
