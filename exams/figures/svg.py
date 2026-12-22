"""Low-level SVG helpers shared by every figure type: one style for all figures."""
import math
from html import escape

FONT = "font-family='Helvetica, Arial, sans-serif'"
INK = '#111827'
GRID = '#e5e7eb'
AXIS = '#374151'
SERIES = ['#1d4ed8', '#b91c1c', '#047857', '#b45309', '#6d28d9', '#0e7490']
FILL = ['#93c5fd', '#fca5a5', '#86efac', '#fcd34d', '#c4b5fd', '#67e8f9']


def esc(s):
    return escape(str(s), quote=True)


def num(v):
    """Short number text for SVG attributes."""
    return f'{v:.2f}'.rstrip('0').rstrip('.') if isinstance(v, float) else str(v)


def tick_label(v):
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f'{v:.3g}'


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


def svg_open(width, height, label='Figure'):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {num(width)} {num(height)}' "
            f"width='{num(width)}' height='{num(height)}' role='img' aria-label='{esc(label)}' {FONT} font-size='13'>")


def text(x, y, s, anchor='middle', size=13, weight='normal', color=INK, baseline='middle', italic=False, rotate=None):
    extra = f" transform='rotate({rotate} {num(x)} {num(y)})'" if rotate is not None else ''
    style = " font-style='italic'" if italic else ''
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
