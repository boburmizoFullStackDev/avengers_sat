"""`graph`: a coordinate plane with functions, points, segments, lines and inequality shading.

{
  "type": "graph",
  "x": [-2, 6], "y": [-3, 8],          axis ranges (required)
  "grid": 1,                           grid step (or [xstep, ystep]); 0/false = no grid
  "ticks": 1,                          number step on the axes (default: same as grid, or automatic)
  "numbers": true,                     show numbers on the axes
  "xlabel": "x", "ylabel": "y",
  "width": 360, "height": 300,
  "plots": [
    {"fn": "x^2 - 4*x + 3", "domain": [-1, 5], "dashed": false, "label": "f",
     "shade": "above" | "below", "points": [[1, 0]]},          points here must lie on fn
    {"points": [[1, 0], [3, 0]], "label": true | ["A", "B"], "open": false,
     "on": 0, "free": false},                                   see validate()
    {"segment": [[0, 0], [2, 3]], "dashed": false},
    {"vline": 3, "dashed": true, "shade": "left" | "right"},
    {"hline": 2, "dashed": true}
  ]
}
"""
import math

from . import svg
from .functions import FunctionError, compile_fn, point_on

SAMPLES = 480


def _as_pair(v, name, errors):
    if not (isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(a, (int, float)) for a in v) and v[0] < v[1]):
        errors.append(f'"{name}" must be [min, max] with min < max.')
        return False
    return True


def _points(item):
    return item.get('points') or []


def validate(spec):
    errors = []
    _as_pair(spec.get('x'), 'x', errors)
    _as_pair(spec.get('y'), 'y', errors)
    plots = spec.get('plots', [])
    if not isinstance(plots, list):
        return errors + ['"plots" must be a list.']
    fn_index = {}
    for i, p in enumerate(plots):
        if not isinstance(p, dict):
            errors.append(f'plots[{i}] must be an object.')
            continue
        if 'fn' in p:
            try:
                compile_fn(p['fn'])
                fn_index[i] = p['fn']
            except FunctionError as exc:
                errors.append(f'plots[{i}]: {exc}')
            if 'domain' in p:
                _as_pair(p['domain'], f'plots[{i}].domain', errors)
            if p.get('shade') not in (None, 'above', 'below'):
                errors.append(f'plots[{i}].shade must be "above" or "below".')
        elif 'vline' in p or 'hline' in p:
            v = p.get('vline', p.get('hline'))
            if not isinstance(v, (int, float)):
                errors.append(f'plots[{i}]: vline/hline must be a number.')
        elif 'segment' in p:
            seg = p['segment']
            if not (isinstance(seg, list) and len(seg) == 2 and all(_is_xy(a) for a in seg)):
                errors.append(f'plots[{i}].segment must be [[x1, y1], [x2, y2]].')
        elif 'points' not in p:
            errors.append(f'plots[{i}] needs one of fn, points, segment, vline, hline.')
        for pt in _points(p):
            if not _is_xy(pt):
                errors.append(f'plots[{i}]: point {pt!r} must be [x, y].')
    if errors:
        return errors

    # Every point that belongs to a function must lie on it.
    only_fn = next(iter(fn_index.values())) if len(fn_index) == 1 else None
    for i, p in enumerate(plots):
        pts = _points(p)
        if not pts:
            continue
        if 'fn' in p:
            target = p['fn']
        elif 'on' in p:
            target = fn_index.get(p['on'])
            if target is None:
                errors.append(f'plots[{i}].on = {p["on"]!r} is not the index of a function plot.')
                continue
        elif only_fn is not None and not p.get('free'):
            target = only_fn
        else:
            continue
        for x, y in pts:
            if not point_on(target, x, y):
                errors.append(f'plots[{i}]: point ({x}, {y}) is not on y = {target}. '
                              f'Fix the point, or mark the item "free": true if it is not meant to be on the graph.')
    return errors


def _is_xy(v):
    return isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(a, (int, float)) for a in v)


def axes(plane, spec, uid):
    """Grid, axes and numbers for a coordinate plane. Shared by graph, scatter and line."""
    out = []
    grid = spec.get('grid', 1)
    gx, gy = (grid if isinstance(grid, list) else [grid, grid])
    if gx:
        for v in svg.ticks(plane.x0, plane.x1, gx):
            out.append(svg.line(plane.px(v), plane.top, plane.px(v), plane.top + plane.h, svg.GRID, 1))
    if gy:
        for v in svg.ticks(plane.y0, plane.y1, gy):
            out.append(svg.line(plane.left, plane.py(v), plane.left + plane.w, plane.py(v), svg.GRID, 1))

    tick = spec.get('ticks')
    tx, ty = (tick if isinstance(tick, list) else [tick, tick])
    tx = tx or (gx if gx else svg.nice_step(plane.x1 - plane.x0))
    ty = ty or (gy if gy else svg.nice_step(plane.y1 - plane.y0))
    # Skip labels on a dense grid.
    while (plane.x1 - plane.x0) / tx > 14:
        tx *= 2
    while (plane.y1 - plane.y0) / ty > 12:
        ty *= 2

    # Axes sit at 0 when 0 is in range, else on the plot edge.
    ax_y = plane.py(0) if plane.y0 <= 0 <= plane.y1 else plane.top + plane.h
    ax_x = plane.px(0) if plane.x0 <= 0 <= plane.x1 else plane.left
    marker = f'ar-{uid}'
    out.append(svg.arrow_marker(marker, svg.AXIS))
    arrows = f" marker-end='url(#{marker})' marker-start='url(#{marker})'"
    out.append(svg.line(plane.left - 4, ax_y, plane.left + plane.w + 4, ax_y, svg.AXIS, 1.4, extra=arrows))
    out.append(svg.line(ax_x, plane.top + plane.h + 4, ax_x, plane.top - 4, svg.AXIS, 1.4, extra=arrows))

    if spec.get('numbers', True):
        for v in svg.ticks(plane.x0, plane.x1, tx):
            if abs(v) < 1e-9 and plane.x0 < 0 < plane.x1 and plane.y0 < 0 < plane.y1:
                continue
            x = plane.px(v)
            out.append(svg.line(x, ax_y - 3, x, ax_y + 3, svg.AXIS, 1))
            out.append(svg.text(x, ax_y + 13, svg.tick_label(v), size=11, color=svg.AXIS))
        for v in svg.ticks(plane.y0, plane.y1, ty):
            if abs(v) < 1e-9 and plane.x0 < 0 < plane.x1:
                continue
            y = plane.py(v)
            out.append(svg.line(ax_x - 3, y, ax_x + 3, y, svg.AXIS, 1))
            out.append(svg.text(ax_x - 6, y, svg.tick_label(v), anchor='end', size=11, color=svg.AXIS))
        if plane.x0 < 0 < plane.x1 and plane.y0 < 0 < plane.y1:
            out.append(svg.text(ax_x - 6, ax_y + 12, '0', anchor='end', size=11, color=svg.AXIS))

    if spec.get('xlabel', 'x'):
        out.append(svg.text(plane.left + plane.w + 2, ax_y - 10, spec.get('xlabel', 'x'), anchor='end', italic=True))
    if spec.get('ylabel', 'y'):
        out.append(svg.text(ax_x + 8, plane.top + 2, spec.get('ylabel', 'y'), anchor='start', italic=True))
    return out


def fn_paths(plane, source, domain):
    """SVG path data for y = f(x), broken at gaps and asymptotes."""
    f = compile_fn(source)
    a, b = domain
    span_y = plane.y1 - plane.y0
    pieces, current, prev = [], [], None
    for i in range(SAMPLES + 1):
        x = a + (b - a) * i / SAMPLES
        y = f(x)
        jump = prev is not None and not math.isnan(y) and abs(y - prev) > span_y * 2
        if math.isnan(y) or jump or abs(y) > 1e6:
            if len(current) > 1:
                pieces.append(current)
            current = [] if math.isnan(y) or abs(y) > 1e6 else [(x, y)]
            prev = None if math.isnan(y) else y
            continue
        current.append((x, y))
        prev = y
    if len(current) > 1:
        pieces.append(current)
    lo, hi = plane.y0 - span_y * 3, plane.y1 + span_y * 3
    out = []
    for piece in pieces:
        pts = [plane.pt(x, min(max(y, lo), hi)) for x, y in piece]
        out.append('M' + ' L'.join(f'{svg.num(px)},{svg.num(py)}' for px, py in pts))
    return out, pieces


def render(spec, uid):
    w, h = spec.get('width', 360), spec.get('height', 300)
    plane = svg.Plane(spec['x'], spec['y'], w, h)
    clip = f'clip-{uid}'
    body = [plane.clip_def(clip)] + axes(plane, spec, uid)
    shades, curves, marks = [], [], []
    color_i = 0
    for p in spec.get('plots', []):
        color = p.get('color') or svg.SERIES[color_i % len(svg.SERIES)]
        if 'fn' in p:
            domain = p.get('domain') or [plane.x0, plane.x1]
            ds, pieces = fn_paths(plane, p['fn'], domain)
            if p.get('shade'):
                edge = plane.y1 + 1 if p['shade'] == 'above' else plane.y0 - 1
                for piece in pieces:
                    pts = [plane.pt(x, max(min(y, plane.y1 + 1), plane.y0 - 1)) for x, y in piece]
                    d = 'M' + ' L'.join(f'{svg.num(a)},{svg.num(b)}' for a, b in pts)
                    d += f' L{svg.num(pts[-1][0])},{svg.num(plane.py(edge))} L{svg.num(pts[0][0])},{svg.num(plane.py(edge))} Z'
                    shades.append(svg.path(d, color=None, fill=svg.FILL[color_i % len(svg.FILL)], opacity=0.35, clip=clip))
            for d in ds:
                curves.append(svg.path(d, color=color, width=2.2, dashed=p.get('dashed', False), clip=clip))
            if p.get('label') and pieces:
                lx, ly = _label_spot(plane, pieces)
                marks.append(svg.text(lx, ly, p['label'], anchor='start', italic=True, color=color, weight='bold'))
            color_i += 1
        elif 'vline' in p:
            x = plane.px(p['vline'])
            if p.get('shade') in ('left', 'right'):
                x0 = plane.left if p['shade'] == 'left' else x
                x1 = x if p['shade'] == 'left' else plane.left + plane.w
                shades.append(f"<rect x='{svg.num(x0)}' y='{svg.num(plane.top)}' width='{svg.num(x1 - x0)}' "
                              f"height='{svg.num(plane.h)}' fill='{svg.FILL[color_i % len(svg.FILL)]}' fill-opacity='0.35'/>")
            curves.append(svg.line(x, plane.top, x, plane.top + plane.h, color, 2, p.get('dashed', False)))
            color_i += 1
        elif 'hline' in p:
            y = plane.py(p['hline'])
            curves.append(svg.line(plane.left, y, plane.left + plane.w, y, color, 2, p.get('dashed', False)))
            color_i += 1
        elif 'segment' in p:
            (x1, y1), (x2, y2) = p['segment']
            curves.append(svg.line(*plane.pt(x1, y1), *plane.pt(x2, y2), color, 2.2, p.get('dashed', False)))
            color_i += 1
        for j, (x, y) in enumerate(_points(p)):
            px_, py_ = plane.pt(x, y)
            marks.append(svg.dot(px_, py_, open_=p.get('open', False)))
            label = p.get('label') if 'fn' not in p else None
            if label is True:
                txt = f'({svg.tick_label(x)}, {svg.tick_label(y)})'
            elif isinstance(label, list) and j < len(label):
                txt = label[j]
            else:
                txt = None
            if txt:
                marks.append(svg.text(px_ + 6, py_ - 10, txt, anchor='start', size=12))
    return (svg.svg_open(w, h, 'Graph') + ''.join(body) + ''.join(shades) + ''.join(curves)
            + ''.join(marks) + '</svg>')


def _label_spot(plane, pieces):
    """Put a function's label near the right end of its visible part."""
    for piece in reversed(pieces):
        for x, y in reversed(piece):
            if plane.y0 <= y <= plane.y1 and plane.x0 <= x <= plane.x1:
                px_, py_ = plane.pt(x, y)
                return min(px_ + 4, plane.left + plane.w - 14), max(py_ - 10, plane.top + 8)
    return plane.left + 6, plane.top + 8
