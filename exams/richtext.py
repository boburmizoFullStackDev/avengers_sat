"""The little formatting a question text may carry: <u>, <b> and <i>, everything else is escaped.

Many Reading & Writing questions depend on underlined words, so texts are plain text plus these three tags.
"\\$" is a real dollar sign: it is put in its own <span> so KaTeX never pairs it with another one. Inside a
formula ($...$) it is left for KaTeX. static/js/common.js (SAT.richText) does the same in the browser.
"""
import re
from html import escape

from django.utils.safestring import mark_safe

TAGS = ('u', 'b', 'i')
_TAG = re.compile(r'&lt;(/?)([ubi])&gt;')
_DOLLAR = re.compile(r'\\\$|\$\$.*?\$\$|\$(?:\\.|[^$\\])*\$', re.S)
_RAW_TAG = re.compile(r'<(/?)([ubi])>')


def rich(text):
    """Plain question text -> safe HTML."""
    html = escape(str(text if text is not None else ''), quote=True)
    if not tag_error(text):
        html = _TAG.sub(r'<\1\2>', html)
    return mark_safe(_DOLLAR.sub(lambda m: '<span>$</span>' if m.group() == '\\$' else m.group(), html))


def tag_error(text):
    """A message when the <u>/<b>/<i> tags in a text are not balanced, else ''."""
    stack = []
    for closing, name in _RAW_TAG.findall(str(text or '')):
        if not closing:
            stack.append(name)
        elif not stack or stack.pop() != name:
            return f'"</{name}>" does not close the last open tag.'
    return f'"<{stack[-1]}>" is never closed.' if stack else ''
