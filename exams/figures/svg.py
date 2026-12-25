"""Low-level SVG helpers shared by every figure type: one style for all figures.

The style follows the official digital SAT (Bluebook): black and grey only, serif text, thin black grid
lines, plain-weight titles, and series told apart by shade, dash pattern and marker shape, never by colour.
"""
import math
from html import escape

FONT = "font-family='\"Source Serif 4\", Georgia, \"Times New Roman\", serif'"
INK = '#1a1a1a'
GRID = '#1a1a1a'
GRID_WIDTH = 0.7
AXIS = '#1a1a1a'
SERIES = ['#1a1a1a', '#6f7072', '#3f4042', '#97989a']       # curves on a coordinate plane
FILL = ['#8f9093', '#b9babd', '#6f7072', '#d3d4d6']         # shaded regions
BARS = ['#58595b', '#bcbec0', '#ffffff', '#8a8c8e', '#1a1a1a', '#e3e4e5']


def esc(s):
    return escape(str(s), quote=True)


def num(v):
    """Short number text for SVG attributes."""
    return f'{v:.2f}'.rstrip('0').rstrip('.') if isinstance(v, float) else str(v)


def tick_label(v):
    if abs(v - round(v)) < 1e-9:
        text = f'{round(v):,}' if abs(v) >= 10000 else str(round(v))  # 1,000 to 9,999 may be years: no comma
    else:
        text = f'{v:.3g}'
    return text.replace('-', '\u2212')


def ticks(lo, hi, step):
    """Values lo..hi at multiples of step (inclusive, float-safe)."""
    if not step or step <= 0:
        return []
    start = math.ceil(lo / step - 1e-9)
    end = math.floor(hi / step + 1e-9)
    if end - start > 400:
        return []
    return [round(i * step, 10) for i in range(start, end + 1)]


def nice_step(span, target=8):
    """A 1/2/5×10^k step giving about `target` intervals across `span`."""
    if span <= 0:
        return 1
    raw = span / target
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


_NARROW, _WIDE = set("iljtfrI.,:;'|!()[]- "), set('mwMW%@')


def text_width(s, size):
    """Rough width of a serif text in px (there is no font to measure on the server)."""
    return size * sum(.35 if c in _NARROW else .88 if c in _WIDE else .70 if c.isupper() else .56 for c in str(s))


def wrap_even(s, width, size):
    """Like wrap(), but with lines of similar length, so a title never ends in one lonely word."""
    lines = wrap(s, width, size)
    if len(lines) < 2 or '\n' in str(s):
        return lines
    while width > 60:
        width -= 8
        tighter = wrap(s, width, size)
        if len(tighter) > len(lines) or max(text_width(t, size) for t in tighter) > width:
            break
        lines = tighter
    return lines


def wrap(s, width, size):
    """Split a label into lines at most `width` px wide; "\\n" forces a break."""
    lines = []
    for part in str(s).split('\n'):
        current = ''
        for word in part.split():
            trial = f'{current} {word}'.strip()
            if current and text_width(trial, size) > width:
                lines.append(current)
                current = word
            else:
                current = trial
        lines.append(current)
    return lines


def svg_open(width, height, label='Figure'):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {num(width)} {num(height)}' "
            f"width='{num(width)}' height='{num(height)}' role='img' aria-label='{esc(label)}' {FONT} font-size='13'>")


def text(x, y, s, anchor='middle', size=13, weight='normal', color=INK, baseline='middle', italic=False, rotate=None,
         halo=False):
    extra = f" transform='rotate({rotate} {num(x)} {num(y)})'" if rotate is not None else ''
    style = " font-style='italic'" if italic else ''
    if halo:  # a white edge keeps numbers readable on top of the black grid
        style += " stroke='#fff' stroke-width='4' stroke-linejoin='round' paint-order='stroke'"
    return (f"<text x='{num(x)}' y='{num(y)}' text-anchor='{anchor}' dominant-baseline='{baseline}' "
            f"font-size='{size}' font-weight='{weight}' fill='{color}'{style}{extra}>{esc(s)}</text>")


def line(x1, y1, x2, y2, color=INK, width=1.5, dashed=False, extra=''):
    dash = " stroke-dasharray='6 4'" if dashed else ''
    return (f"<line x1='{num(x1)}' y1='{num(y1)}' x2='{num(x2)}' y2='{num(y2)}' stroke='{color}' "
            f"stroke-width='{width}'{dash}{extra}/>")


def circle(cx, cy, r, stroke=INK, fill='none', width=1.5, dashed=False):
    dash = " stroke-dasharray='6 4'" if dashed else ''
    return (f"<circle cx='{num(cx)}' cy='{num(cy)}' r='{num(r)}' stroke='{stroke}' fill='{fill}' "
            f"stroke-width='{width}'{dash}/>")


def dot(cx, cy, open_=False, color=INK, r=4):
    return circle(cx, cy, r, stroke=color, fill='#fff' if open_ else color, width=1.8)


def path(d, color=INK, width=2, fill='none', dashed=False, opacity=None, clip=None):
    dash = " stroke-dasharray='7 5'" if dashed else ''
    op = f" fill-opacity='{opacity}'" if opacity is not None else ''
    cl = f" clip-path='url(#{clip})'" if clip else ''
    stroke = f"stroke='{color}' stroke-width='{width}'" if color else "stroke='none'"
    return f"<path d='{d}' {stroke} fill='{fill}'{op}{dash}{cl} stroke-linejoin='round' stroke-linecap='round'/>"


def arrow_marker(mid, color=AXIS, size=7, px=False):
    units = " markerUnits='userSpaceOnUse'" if px else ''
    return (f"<defs><marker id='{mid}' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='{size}' markerHeight='{size}'"
            f"{units} orient='auto-start-reverse'><path d='M0,0 L10,5 L0,10 z' fill='{color}'/></marker></defs>")


class Plane:
    """Maps data coordinates (x right, y up) to SVG pixels inside a padded box."""

    def __init__(self, xr, yr, width=360, height=300, pad=(16, 16, 30, 36)):
        self.x0, self.x1 = float(xr[0]), float(xr[1])
        self.y0, self.y1 = float(yr[0]), float(yr[1])
        self.width, self.height = width, height
        self.top, self.right, self.bottom, self.left = pad
        self.w = width - self.left - self.right
        self.h = height - self.top - self.bottom

    def px(self, x):
        return self.left + (float(x) - self.x0) / (self.x1 - self.x0) * self.w

    def py(self, y):
        return self.top + (self.y1 - float(y)) / (self.y1 - self.y0) * self.h

    def pt(self, x, y):
        return self.px(x), self.py(y)

    def clip_def(self, cid):
        return (f"<defs><clipPath id='{cid}'><rect x='{num(self.left)}' y='{num(self.top)}' "
                f"width='{num(self.w)}' height='{num(self.h)}'/></clipPath></defs>")
