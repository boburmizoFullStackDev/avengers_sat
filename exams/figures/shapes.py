"""table, numberline and geometry figures.

table       {"headers": ["x", "f(x)"], "rows": [[0, 3], [1, 0]], "caption": "...", "row_headers": false,
             "groups": [["", 1], ["Eye color", 2]],        a row above the headers: [text, columns]
             "notes": ["Rows may not add up to 100 because of rounding."]}
            Cells are text; KaTeX in a cell ("$\\frac{1}{2}$") is rendered by the page.

numberline  {"x": [-5, 5], "step": 1, "points": [{"x": 2, "open": true, "label": "a"}],
             "rays": [{"from": 2, "dir": "right", "open": true}],
             "segments": [{"from": -1, "to": 3, "open": [false, true]}]}

geometry    {"points": {"A": [0, 0], "B": [4, 0], "C": [0, 3]},
             "polygons": [["A", "B", "C"]],
             "segments": [["A", "C"], {"from": "B", "to": "D", "dashed": true}],
             "sides": [{"from": "A", "to": "B", "label": "4"}],
             "circles": [{"center": "O", "r": 3} | {"center": "O", "through": "A"}],
             "ellipses": [{"center": "O", "rx": 3, "ry": 1, "back_dashed": true}],    upper half dashed;
                                                                  "half": "front" | "back" draws one half only
             "shaded": [["A", "B", "C"]],                                              grey areas
             "dims": [{"from": [0, -1], "to": [5, -1]}],                               measuring lines with arrow heads
             "dots": ["O"],                                       these points only (with "hide_points")
             "arcs": [{"center": "O", "r": 2, "from": 0, "to": 90, "label": "..."}],   degrees, counter-clockwise
             "angles": [{"at": "C", "from": "A", "to": "B", "right": true, "label": "x°"}],
             "ticks": [{"from": "A", "to": "B", "count": 1}],                         equal-length marks
             "labels": [{"at": [x, y] | "A", "text": "..."}],
             "hide_points": false, "not_to_scale": true}
"""
import math
import re

from exams.richtext import rich

from . import svg

VARIABLE = re.compile(r'[A-Za-zℓ]°?')                   # labels written in italics


# ---------- table ----------

def validate_table(spec):
    rows = spec.get('rows')
    if not isinstance(rows, list) or not rows or not all(isinstance(r, list) for r in rows):
        return ['table needs "rows": [[...], ...].']
    width = len(spec['headers']) if isinstance(spec.get('headers'), list) else len(rows[0])
    if any(len(r) != width for r in rows):
        return [f'every table row must have {width} cells.']
    groups = spec.get('groups')
    if groups is not None and (not isinstance(groups, list) or sum(g[1] for g in groups) != width):
        return [f'table "groups" must cover {width} columns.']
    if not isinstance(spec.get('notes', []), list):
        return ['table "notes" must be a list of texts.']
    return []


def render_table(spec, uid):
    def cell(tag, v):
        return f'<{tag}>{rich(v)}</{tag}>'

    out = ["<table class='fig-table'>"]
    if spec.get('caption'):
        out.append(f"<caption>{rich(spec['caption'])}</caption>")
    head = ''
    if spec.get('groups'):
        head += '<tr>' + ''.join(f"<th colspan='{int(n)}'>{rich(t)}</th>" for t, n in spec['groups']) + '</tr>'
    if spec.get('headers'):
        head += '<tr>' + ''.join(cell('th', h) for h in spec['headers']) + '</tr>'
    if head:
        out.append(f'<thead>{head}</thead>')
    out.append('<tbody>')
    for row in spec['rows']:
        cells = [cell('th' if spec.get('row_headers') and i == 0 else 'td', v) for i, v in enumerate(row)]
        out.append('<tr>' + ''.join(cells) + '</tr>')
    out.append('</tbody></table>')
    out.extend(f"<div class='fig-note'>{rich(n)}</div>" for n in spec.get('notes', []))
    return ''.join(out)


# ---------- number line ----------

def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_numberline(spec):
    xr = spec.get('x')
    if not (isinstance(xr, list) and len(xr) == 2 and all(_is_num(v) for v in xr) and xr[0] < xr[1]):
        return ['numberline needs "x": [min, max].']
    errors = []
    for i, p in enumerate(spec.get('points', [])):
        if not isinstance(p, dict) or not _is_num(p.get('x')):
            errors.append(f'points[{i}] needs a number "x".')
    for i, r in enumerate(spec.get('rays', [])):
        if not isinstance(r, dict) or not _is_num(r.get('from')) or r.get('dir') not in ('left', 'right'):
            errors.append(f'rays[{i}] needs "from" and "dir": "left" | "right".')
    for i, s in enumerate(spec.get('segments', [])):
        if not isinstance(s, dict) or not _is_num(s.get('from')) or not _is_num(s.get('to')):
            errors.append(f'segments[{i}] needs "from" and "to".')
    return errors


def render_numberline(spec, uid):
    w = spec.get('width', 420)
    h = 70
    y = 34
    plane = svg.Plane(spec['x'], [0, 1], w, h, pad=(0, 26, 0, 26))
    marker = f'nl-{uid}'
    hl = f'nlh-{uid}'
    out = [svg.arrow_marker(marker, svg.AXIS),
           svg.arrow_marker(hl, svg.SERIES[0], size=14, px=True),
           svg.line(plane.left - 14, y, plane.left + plane.w + 14, y, svg.AXIS, 1.5,
                    extra=f" marker-end='url(#{marker})' marker-start='url(#{marker})'")]
    step = spec.get('step') or svg.nice_step(plane.x1 - plane.x0, 10)
    labels = spec.get('labels', True)
    for v in svg.ticks(plane.x0, plane.x1, step):
        x = plane.px(v)
        out.append(svg.line(x, y - 6, x, y + 6, svg.AXIS, 1.2))
        if labels:
            out.append(svg.text(x, y + 20, svg.tick_label(v), size=12, color=svg.AXIS))
    color = svg.SERIES[0]
    dots = []
    for s in spec.get('segments', []):
        x1, x2 = plane.px(s['from']), plane.px(s['to'])
        out.append(svg.line(x1, y, x2, y, color, 4))
        opened = s.get('open', [False, False])
        dots.append(svg.dot(x1, y, open_=opened[0], color=color, r=5.5))
        dots.append(svg.dot(x2, y, open_=opened[1], color=color, r=5.5))
    for r in spec.get('rays', []):
        x = plane.px(r['from'])
        end = plane.left + plane.w + 12 if r['dir'] == 'right' else plane.left - 12
        out.append(svg.line(x, y, end, y, color, 4, extra=f" marker-end='url(#{hl})'"))
        dots.append(svg.dot(x, y, open_=r.get('open', False), color=color, r=5.5))
    for p in spec.get('points', []):
        x = plane.px(p['x'])
        dots.append(svg.dot(x, y, open_=p.get('open', False), color=color, r=5.5))
        if p.get('label'):
            dots.append(svg.text(x, y - 16, p['label'], size=12, italic=True))
    return svg.svg_open(w, h, 'Number line') + ''.join(out) + ''.join(dots) + '</svg>'


# ---------- geometry ----------

def _resolve(points, ref):
    if isinstance(ref, str):
        return points.get(ref)
    if isinstance(ref, list) and len(ref) == 2 and all(_is_num(v) for v in ref):
        return ref
    return None


def validate_geometry(spec):
    pts = spec.get('points')
    if not isinstance(pts, dict) or not pts:
        return ['geometry needs "points": {"A": [x, y], ...}.']
    errors = [f'point {k} must be [x, y].' for k, v in pts.items()
              if not (isinstance(v, list) and len(v) == 2 and all(_is_num(a) for a in v))]
    if errors:
        return errors

    def need(ref, where):
        if _resolve(pts, ref) is None:
            errors.append(f'{where}: unknown point {ref!r}.')

    for i, poly in enumerate(spec.get('polygons', [])):
        for ref in poly:
            need(ref, f'polygons[{i}]')
    for i, s in enumerate(spec.get('segments', []) + spec.get('sides', []) + spec.get('ticks', [])):
        a, b = (s['from'], s['to']) if isinstance(s, dict) else (s[0], s[1])
        need(a, 'segment')
        need(b, 'segment')
    for i, c in enumerate(spec.get('circles', []) + spec.get('arcs', [])):
        need(c.get('center'), 'circle/arc center')
        if 'through' in c:
            need(c['through'], 'circle through')
        elif not _is_num(c.get('r')) or c['r'] <= 0:
            errors.append('circle/arc needs a positive "r" or "through".')
    for e in spec.get('ellipses', []):
        need(e.get('center'), 'ellipse center')
        if not all(_is_num(e.get(k)) and e[k] > 0 for k in ('rx', 'ry')):
            errors.append('ellipse needs positive "rx" and "ry".')
        if e.get('half') not in (None, 'front', 'back'):
            errors.append('ellipse "half" must be "front" or "back".')
    for poly in spec.get('shaded', []) + [spec.get('dots', [])]:
        for ref in poly:
            need(ref, 'shaded/dots')
    for d in spec.get('dims', []):
        need(d.get('from'), 'dims')
        need(d.get('to'), 'dims')
    for i, a in enumerate(spec.get('angles', [])):
        for k in ('at', 'from', 'to'):
            need(a.get(k), f'angles[{i}].{k}')
    for i, lab in enumerate(spec.get('labels', [])):
        need(lab.get('at'), f'labels[{i}]')
    return errors


def render_geometry(spec, uid):
    pts = {k: (float(v[0]), float(v[1])) for k, v in spec['points'].items()}
    circles = []
    for c in spec.get('circles', []):
        cx, cy = _resolve(pts, c['center'])
        r = math.dist((cx, cy), _resolve(pts, c['through'])) if 'through' in c else c['r']
        circles.append((cx, cy, r, c))
    xs = [p[0] for p in pts.values()] + [c[0] + s * c[2] for c in circles for s in (-1, 1)]
    ys = [p[1] for p in pts.values()] + [c[1] + s * c[2] for c in circles for s in (-1, 1)]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
    margin = span * 0.14
    xr, yr = [min(xs) - margin, max(xs) + margin], [min(ys) - margin, max(ys) + margin]
    xspan, yspan = xr[1] - xr[0], yr[1] - yr[0]
    scale = min(spec.get('width', 340) / xspan, spec.get('height', 320) / yspan)
    w, h = xspan * scale, yspan * scale
    extra_h = 22 if spec.get('not_to_scale') else 0
    plane = svg.Plane(xr, yr, w, h, pad=(0, 0, 0, 0))

    def P(ref):
        x, y = _resolve(pts, ref)
        return plane.pt(x, y)

    cx_all = sum(p[0] for p in pts.values()) / len(pts)
    cy_all = sum(p[1] for p in pts.values()) / len(pts)
    out = []
    for poly in spec.get('shaded', []):
        out.append(svg.path('M' + ' L'.join('{},{}'.format(*map(svg.num, P(r))) for r in poly) + ' Z', color='none', width=0, fill='#BFC0C2'))
    for poly in spec.get('polygons', []):
        d = 'M' + ' L'.join('{},{}'.format(*map(svg.num, P(r))) for r in poly) + ' Z'
        out.append(svg.path(d, color=svg.INK, width=1.8, fill='none'))
    for cx, cy, r, c in circles:
        out.append(svg.circle(*plane.pt(cx, cy), r * scale, svg.INK, 'none', 1.8, c.get('dashed', False)))
    for s in spec.get('segments', []):
        a, b = (s['from'], s['to']) if isinstance(s, dict) else (s[0], s[1])
        dashed = s.get('dashed', False) if isinstance(s, dict) else False
        out.append(svg.line(*P(a), *P(b), svg.INK, 1.8, dashed))
    for e in spec.get('ellipses', []):
        x, y = P(e['center'])
        rx, ry = svg.num(e['rx'] * scale), svg.num(e['ry'] * scale)
        a, b, y = svg.num(x - e['rx'] * scale), svg.num(x + e['rx'] * scale), svg.num(y)
        for sweep in {'front': (0,), 'back': (1,)}.get(e.get('half'), (1, 0)):  # the upper half, then the lower half
            out.append(svg.path(f'M{a},{y} A{rx},{ry} 0 0 {sweep} {b},{y}', color=svg.INK, width=1.8,
                                dashed=bool(sweep and e.get('back_dashed'))))
    for a in spec.get('arcs', []):
        cx, cy = _resolve(pts, a['center'])
        r = math.dist((cx, cy), _resolve(pts, a['through'])) if 'through' in a else a['r']
        t0, t1 = math.radians(a.get('from', 0)), math.radians(a.get('to', 90))
        x0, y0 = plane.pt(cx + r * math.cos(t0), cy + r * math.sin(t0))
        x1, y1 = plane.pt(cx + r * math.cos(t1), cy + r * math.sin(t1))
        large = 1 if (a.get('to', 90) - a.get('from', 0)) % 360 > 180 else 0
        out.append(svg.path(f'M{svg.num(x0)},{svg.num(y0)} A{svg.num(r * scale)},{svg.num(r * scale)} 0 {large} 0 '
                            f'{svg.num(x1)},{svg.num(y1)}', color=svg.SERIES[0], width=2.2))
        if a.get('label'):
            tm = (t0 + t1) / 2
            lx, ly = plane.pt(cx + r * 1.18 * math.cos(tm), cy + r * 1.18 * math.sin(tm))
            out.append(svg.text(lx, ly, a['label'], size=13))
    for d in spec.get('dims', []):
        out.extend(_dimension(P(d['from']), P(d['to'])))
    for t in spec.get('ticks', []):
        (ax, ay), (bx, by) = P(t['from']), P(t['to'])
        mx, my = (ax + bx) / 2, (ay + by) / 2
        L = math.hypot(bx - ax, by - ay) or 1
        ux, uy = (bx - ax) / L, (by - ay) / L
        n = t.get('count', 1)
        for k in range(n):
            off = (k - (n - 1) / 2) * 5
            px_, py_ = mx + ux * off, my + uy * off
            out.append(svg.line(px_ - uy * 6, py_ + ux * 6, px_ + uy * 6, py_ - ux * 6, svg.INK, 1.5))
    for a in spec.get('angles', []):
        out.extend(_angle_mark(P(a['at']), P(a['from']), P(a['to']), a))
    for s in spec.get('sides', []):
        (ax, ay), (bx, by) = P(s['from']), P(s['to'])
        if s.get('draw', True):
            out.append(svg.line(ax, ay, bx, by, svg.INK, 1.8, s.get('dashed', False)))
        if s.get('label'):
            mx, my = (ax + bx) / 2, (ay + by) / 2
            L = math.hypot(bx - ax, by - ay) or 1
            nx, ny = -(by - ay) / L, (bx - ax) / L
            ccx, ccy = plane.pt(cx_all, cy_all)
            if (mx + nx - ccx) ** 2 + (my + ny - ccy) ** 2 < (mx - nx - ccx) ** 2 + (my - ny - ccy) ** 2:
                nx, ny = -nx, -ny  # put the label outside the figure
            out.append(svg.text(mx + nx * 13, my + ny * 13, s['label'], size=14, italic=str(s['label']).isalpha() and len(str(s['label'])) == 1))
    if not spec.get('hide_points'):
        ccx, ccy = plane.pt(cx_all, cy_all)
        for name, (x, y) in pts.items():
            px_, py_ = plane.pt(x, y)
            out.append(svg.dot(px_, py_, r=2.8))
            if name.startswith('_'):
                continue
            dx, dy = px_ - ccx, py_ - ccy
            L = math.hypot(dx, dy) or 1
            out.append(svg.text(px_ + dx / L * 13, py_ + dy / L * 13, name, size=14, italic=True))
    for ref in spec.get('dots', []):
        out.append(svg.dot(*P(ref), r=3.4))
    for lab in spec.get('labels', []):
        x, y = P(lab['at'])
        out.append(svg.text(x + lab.get('dx', 0), y + lab.get('dy', 0), lab['text'], size=lab.get('size', 13),
                            italic=bool(VARIABLE.fullmatch(str(lab['text'])))))
    if spec.get('not_to_scale'):
        out.append(f"<text x='{svg.num(w / 2)}' y='{svg.num(h + 14)}' text-anchor='middle' font-size='11' "
                   f"font-style='italic' fill='{svg.AXIS}'>Note: Figure not drawn to scale.</text>")
    pad = 22
    open_tag = svg.svg_open(w + 2 * pad, h + 2 * pad + extra_h, 'Geometry figure').replace(
        "viewBox='0 0", f"viewBox='{-pad} {-pad}", 1)
    return open_tag + ''.join(out) + '</svg>'


def _dimension(a, b):
    """A measuring line: arrow heads at both ends and a short bar across each end."""
    L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    out = [svg.line(*a, *b, svg.INK, 1)]
    for (x, y), k in ((a, 1), (b, -1)):
        tip = [(x, y), (x + k * ux * 8 - uy * 3, y + k * uy * 8 + ux * 3), (x + k * ux * 8 + uy * 3, y + k * uy * 8 - ux * 3)]
        out.append(svg.path('M' + ' L'.join(f'{svg.num(p)},{svg.num(q)}' for p, q in tip) + ' Z', color='none', width=0, fill=svg.INK))
        out.append(svg.line(x - uy * 6, y + ux * 6, x + uy * 6, y - ux * 6, svg.INK, 1))
    return out


def _angle_mark(at, a, b, spec):
    (ox, oy), (ax, ay), (bx, by) = at, a, b
    ua = math.atan2(ay - oy, ax - ox)
    ub = math.atan2(by - oy, bx - ox)
    r = spec.get('size', 18)
    out = []
    if spec.get('right'):
        p1 = (ox + r * 0.7 * math.cos(ua), oy + r * 0.7 * math.sin(ua))
        p3 = (ox + r * 0.7 * math.cos(ub), oy + r * 0.7 * math.sin(ub))
        p2 = (p1[0] + p3[0] - ox, p1[1] + p3[1] - oy)
        out.append(svg.path(f'M{svg.num(p1[0])},{svg.num(p1[1])} L{svg.num(p2[0])},{svg.num(p2[1])} '
                            f'L{svg.num(p3[0])},{svg.num(p3[1])}', color=svg.INK, width=1.4))
    else:
        diff = (ub - ua) % (2 * math.pi)
        sweep = 1
        if diff > math.pi:
            diff = 2 * math.pi - diff
            sweep = 0
        x0, y0 = ox + r * math.cos(ua), oy + r * math.sin(ua)
        x1, y1 = ox + r * math.cos(ub), oy + r * math.sin(ub)
        out.append(svg.path(f'M{svg.num(x0)},{svg.num(y0)} A{r},{r} 0 0 {sweep} {svg.num(x1)},{svg.num(y1)}',
                            color=svg.SERIES[1], width=1.6))
    if spec.get('label'):
        mid = math.atan2(math.sin(ua) + math.sin(ub), math.cos(ua) + math.cos(ub))
        out.append(svg.text(ox + (r + 13) * math.cos(mid), oy + (r + 13) * math.sin(mid), spec['label'], size=13))
    return out
